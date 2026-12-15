"""Lardah: a fighting capture keeps its claims; worm recovery never resumes stale rally paths."""
import unittest
from campaign_probe import Obj, Probe
from rules.thresholds import ACTION, MILITARY, T_STRUCT


class LardahCaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        # one build is ~1.1 GB: kept, every module's build stayed alive for the whole run (6-7 GB)
        cls.p = None

    def setUp(self):
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        self.p.handlers = {}
        self.p.logs.clear()

    def test_fighting_capture_army_refreshes_ownership(self):
        a, target = Obj(posx=100, posy=0, isFighting=True, free=False), Obj(posx=100, posy=0)
        owned = {a: 99}
        p = self.p.setup('_emit_muster', my=[a], mlen=1, ffv=target, bcmc=owned, t=100,
                         orders=[], att=False, fac=Obj(), zero=0)
        p.maps[p.map_ids['tkp']][a] = 65
        p.maps[p.map_ids['tkt']][a] = 99
        p.maps[p.map_ids['bccap']][a] = target
        for now in (100, 105, 110, 115):
            p.regs[p.frame['t']] = now
            p.handlers[p.frame['helpers']['claim']] = lambda army, rank: p.claim(army, rank, now)
            p.run(p.fb.labels['mu'] - 1, {'mud'})
            self.assertEqual(owned[a], now)
            self.assertEqual(p.maps[p.map_ids['tkp']][a], 65)
            self.assertEqual(p.maps[p.map_ids['tkt']][a], now)
            self.assertIs(p.maps[p.map_ids['bccap']][a], target)
            self.assertFalse(p.claim(a, 50, now + 4))
        p.regs[p.frame['ffv']] = None
        p.regs[p.frame['t']] = 120
        p.run(p.fb.labels['mu'] - 1, {'mud'})
        self.assertEqual(owned[a], 115)
        self.assertTrue(p.claim(a, 50, 124))

    def test_a_tie_keeps_the_owning_capture_and_only_a_higher_ask_or_a_lapse_releases_it(self):
        a, village = Obj(owner=Obj(kind=1)), Obj()
        logs = self.p.logs
        tkp, tkt, owners = (self.p.maps[self.p.map_ids[k]] for k in ('tkp', 'tkt', 'bccap'))
        for ask, now, taken in ((65, 101, False), (60, 101, False), (100, 101, True), (65, 109, True)):
            with self.subTest(ask=ask, now=now):
                tkp[a], tkt[a], owners[a] = 65, 100, village
                logs.clear()
                self.assertEqual(self.p.claim(a, ask, now), taken)
                self.assertEqual(tkp[a], ask if taken else 65)
                self.assertEqual(a in owners, not taken)
                self.assertEqual([(d['e'], d['why'], d['mission']) for d in logs],
                                 [('ownrel', 'claim', village)] if taken else [])
        tkp[a], tkt[a] = 65, 100
        owners.pop(a, None)
        self.assertTrue(self.p.claim(a, 65, 101))  # an unowned tie still yields: a Defense takes a rallying army

    def test_muster_does_not_take_an_army_a_vanilla_order_holds_at_its_priority(self):
        a = Obj(free=False)
        owned = {a: 99}
        p = self.p.setup('_emit_muster', my=[a], mlen=1, ffv=Obj(), bcmc=owned, t=100,
                         orders=[], att=False, fac=Obj(), zero=0)
        p.maps[p.map_ids['tkp']][a] = 65  # the refresher's Defense claim: same value as the muster's own
        p.maps[p.map_ids['tkt']][a] = 99
        p.handlers[p.frame['helpers']['claim']] = lambda *_: self.fail('the muster must not ask')
        p.run(p.fb.labels['mu'] - 1, {'mud'})
        self.assertEqual(owned[a], 99)
        self.assertNotIn(a, p.maps[p.map_ids['bccap']])

    def test_muster_leaves_a_member_refilling_in_a_resupply_order(self):
        # away in a RESUPPLY: it refills first; in a PATROL: still the muster's; at our capture: its besiegers stay
        for kind, distance, renewed in ((4, 400, False), (6, 400, True), (4, 0, True)):
            with self.subTest(kind=kind, distance=distance):
                self.p.logs.clear()
                a = Obj(free=False, posx=distance)
                owned = {a: 99}
                order = Obj(type=kind, priority=1, units=[a])
                fac = Obj(aiController=Obj(aiOrders=Obj(orders=[order])))
                village = Obj()
                p = self.p.setup('_emit_muster', my=[a], mlen=1, ffv=village, bcmc=owned, t=100,
                                 orders=[], att=False, fac=fac, zero=0)
                p.maps[p.map_ids['tkp']][a] = 65  # the muster's own live rally claim
                p.maps[p.map_ids['tkt']][a] = 99
                p.maps[p.map_ids['bccap']][a] = village
                asks = []
                p.handlers[p.frame['helpers']['claim']] = lambda army, rank, asks=asks: asks.append(army) or True
                p.run(p.fb.labels['mu'] - 1, {'mud', 'mu_owned'})
                self.assertEqual(bool(asks), renewed)
                self.assertEqual(owned[a], 100 if renewed else 99)
                stays = [e for e in self.p.logs if e.get('e') == 'stay']
                self.assertEqual([e.get('why') for e in stays], [] if renewed else ['refill'])

    def test_combat_cannot_recruit_a_fighter_or_revive_a_lost_claim(self):
        for stamp, priority, distance in ((None, 65, 0), (89, 65, 0), (99, 100, 0), (99, 65, 400)):
            with self.subTest(stamp=stamp, priority=priority, distance=distance):
                a = Obj(posx=distance, isFighting=True, free=True)
                owned = {a: stamp} if stamp else {}
                p = self.p.setup('_emit_muster', my=[a], mlen=1, ffv=Obj(), bcmc=owned,
                                 t=100, orders=[], att=False, fac=Obj(), zero=0)
                p.maps[p.map_ids['tkp']][a] = priority
                p.maps[p.map_ids['tkt']][a] = 99
                p.handlers[p.frame['helpers']['claim']] = lambda *_: self.fail('unexpected claim')
                p.run(p.fb.labels['mu'] - 1, {'mud'})
                self.assertEqual(owned.get(a), stamp)

    def test_denied_muster_claim_neither_counts_nor_commands(self):
        a = Obj()
        owned = {}
        p = self.p.setup('_emit_muster', my=[a], mlen=1, ffv=Obj(), bcmc=owned, t=100,
                         orders=[], att=True, ffsp=0, ffcap=50000, fac=Obj(), zero=0)
        attempts = []

        def refuse(army, rank):
            attempts.append((army, rank))
            return False

        p.handlers[p.frame['helpers']['claim']] = refuse
        p.run(p.fb.labels['mu'] - 1, {'mud'})
        self.assertEqual(attempts, [(a, 65)])
        self.assertFalse(owned)
        self.assertNotIn(a, p.maps[p.map_ids['bccap']])
        self.assertEqual(p.regs[p.frame['ffsp']], 0)

    def test_capture_shadow_distinguishes_compatible_and_competing_orders(self):
        a, fac, village, other = Obj(), Obj(), Obj(), Obj()
        military, defense, resupply = 1, 2, 4
        for kind, action, destination, age, captured, expected in (
                (military, 'Annex', village, 1, False, 'cap_done'),
                (military, 'Pillage', village, 1, False, 'cap_other'),
                (military, 'Annex', other, 1, False, 'cap_other'),
                (military, 'Pillage', village, 9, False, 'cap_done'),
                (military, 'Pillage', village, 1, True, 'cap_done'),
                (defense, None, None, 1, False, 'cap_other'),
                (resupply, None, None, 1, False, 'cap_other'),
                (defense, None, None, 9, False, 'cap_done')):
            with self.subTest(kind=kind, action=action, age=age, captured=captured):
                village['owner'] = fac if captured else None
                order = Obj(target=destination, siegeAction=action)
                p = self.p.setup('_observe_capture', a=a, fac=fac, o=order, t=100, targets={a: village},
                                 kind=kind)
                p.maps[p.map_ids['bcmc']][a] = 100 - age
                p.maps[p.map_ids['bcfan']][fac] = village
                p.maps[p.map_ids['bcffv']][village] = fac
                self.assertEqual(p.run('cap_check', {'cap_done', 'cap_other'}), expected)

    def test_denied_campaign_claim_does_not_stamp_the_approach(self):
        for label, loop, actor in [('gc_ok', 'gcl', 'gca'), ('gz_ok', 'gz', 'z')]:
            with self.subTest(label=label):
                owned = {}
                p = self.p.setup('_emit_go', t=100, bcmc=owned, **{actor: Obj(claim_ok=False)})
                p.run(label, {loop})
                self.assertFalse(owned)

    def test_escape_holds_and_recovery_require_engine_success(self):
        for result in ('Success', 'UnitIsBusy', None):
            with self.subTest(result=result):
                a, order, fled, pending = Obj(), Obj(), {}, {}
                p = self.p.setup('build_worm_flee', mv=a, resume=order, wfled=fled,
                                 pending=pending, t=100)
                p.maps[p.map_ids['ourmv']] = {}
                fb = p.fb
                res = p.frame['res']
                names = [c.name.resolve(p.code) for c in p.code.types[fb.regs[res]].definition.constructs]
                p.regs[res] = names.index(result) if result else None
                send = next(op for op in fb.ops[fb.labels['go']:] if op.op == 'Call4'
                            and op.df['dst'].value == res)
                p.regs[send.df['arg0'].value] = a
                p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100)))
                start = next(i for i in range(fb.labels['go'], fb.labels['nohv'])
                             if fb.ops[i].op == 'JNull' and fb.ops[i].df['reg'].value == res)
                p.run(start, {'nohv'})
                expected = {a: 100} if result == 'Success' else {}
                self.assertEqual(fled, expected)
                self.assertEqual(p.maps[p.map_ids['ourmv']], expected)
                self.assertEqual(pending, {a: order} if result == 'Success' else {})

    def test_worm_recovery_uses_rally_paths_only_during_regroup(self):
        p = self.p
        for phase in (3, 4, 5):
            with self.subTest(phase=phase):
                p.setup('build_worm_release', o=Obj(phase=phase, type=1))
                fb, oreg = p.fb, p.frame['o']
                start = next(i for i, op in enumerate(fb.ops) if op.op == 'Field'
                             and op.df['obj'].value == oreg
                             and p.field_name(oreg, op.df['field'].value) == 'phase')
                target_call = next(i for i in range(start, len(fb.ops)) if fb.ops[i].op.startswith('Call')
                                   and p.names.get(fb.ops[i].df.get('fun').value, '').endswith('AIOrder.getTarget'))
                reached = p.run(start, {'a', target_call})
                self.assertEqual(reached, target_call if phase == 3 else 'a')

    def recovery(self, *, phase=3, current=0, mode=0, sync=None, path=True, point=True,
                 replaced=False, held=False, fighting=False, moving=False, member=True, kind=1):
        a = Obj(isFighting=fighting, isMoving=moving)
        step = Obj(mode=mode, sync=sync, to=Obj(x=31, y=57) if point else None)
        paths = {a: Obj(current=current, steps=[step])} if path else {}
        order = Obj(phase=phase, priority=1, type=kind, units=[a] if member else [],
                    target=Obj() if kind == 1 else None, unitPaths=paths)
        fac = Obj(aiController=Obj(aiOrders=Obj(orders=[order])))
        pending = {a: Obj(order) if replaced else order}
        p = self.p.setup('build_worm_release', fac=fac, my=[a], mlen=1, pending=pending)
        p.handlers[p.frame['helpers']['wormonly']] = lambda army: held
        start = p.fb.labels['a'] - 1
        result = p.run(start, {'end', 'resume_walk'})
        self.assertEqual(bool(pending), held)
        if result == 'resume_walk':
            self.assertEqual((p.regs[p.frame['px']], p.regs[p.frame['py']]), (31, 57))
        if not held:
            self.assertEqual(p.run(start, {'end', 'resume_walk'}), 'end')
        return result

    def test_worm_flee_keeps_a_resupply_and_moves_its_armies(self):
        military, resupply = 1, 4
        for kind, phase, stopped, resumed in ((resupply, 3, False, True), (resupply, 4, False, False),
                                              (military, 3, True, False)):
            with self.subTest(kind=kind, phase=phase):
                a, b2 = Obj(), Obj()
                order = Obj(type=kind, targetType=None, phase=phase, units=[a, b2])
                p = self.p.setup('build_worm_flee', a=a, o=order, grp=None, resume=None, cancel='Cancel')
                fb, oreg = p.fb, p.frame['o']
                start = next(i for i, op in enumerate(fb.ops) if op.op == 'Field' and op.df['obj'].value == oreg
                             and p.field_name(oreg, op.df['field'].value) == 'units')
                p.handlers.update({fid: (lambda arr: list(arr)) for fid, n in p.names.items()
                                   if n.endswith('ArrayObj.copy')})
                p.handlers.update({fid: (lambda o_, why: None) for fid, n in p.names.items()
                                   if n.endswith('AIOrder.stop')})
                p.logs.clear()
                p.run(start, {'odone'})
                self.assertEqual(any(n.endswith('AIOrder.stop') for n, _ in p.calls), stopped)
                # the stop is attributed (step 7: every rule's order change goes through commands._order_change)
                self.assertEqual([(e.get('k'), e.get('src')) for e in p.logs if e.get('e') == 'dstop'],
                                 [('stop', 'worm.build_worm_flee')] if stopped else [])
                self.assertEqual(p.regs[p.frame['grp']], [a, b2])
                self.assertIs(p.regs[p.frame['resume']], order if resumed else None)

    def test_worm_flee_takes_one_army_out_of_a_siege_in_action(self):
        a, b2 = Obj(), Obj()
        order = Obj(type=MILITARY, targetType=T_STRUCT, phase=ACTION, units=[a, b2], target=Obj(posx=0, posy=0))
        p = self.p.setup('build_worm_flee', a=a, o=order, grp=None, resume=None, cancel='Cancel', one=1)
        fb, oreg = p.fb, p.frame['o']
        start = next(i for i, op in enumerate(fb.ops) if op.op == 'Field' and op.df['obj'].value == oreg
                     and p.field_name(oreg, op.df['field'].value) == 'units')
        removed = []
        p.handlers.update({fid: (lambda o_, army: removed.append(army)) for fid, n in p.names.items()
                           if n.endswith('AIOrder.removeUnit')})
        p.logs.clear()
        p.run(start, {'odone'})
        self.assertEqual(removed, [a])  # the siege goes on with the rest
        self.assertFalse(any(n.endswith('AIOrder.stop') for n, _ in p.calls))
        self.assertEqual([(e.get('k'), e.get('src')) for e in p.logs if e.get('e') == 'dstop'],
                         [('removeUnit', 'worm.build_worm_flee')])

    def test_only_the_original_idle_regroup_walk_resumes_once(self):
        self.assertEqual(self.recovery(), 'resume_walk')
        self.assertEqual(self.recovery(kind=4), 'resume_walk')  # a kept Resupply resumes its Regroup walk too
        self.assertEqual(self.recovery(kind=2), 'end')  # a Defense isn't kept: nothing to resume
        self.assertEqual(self.recovery(sync=False), 'resume_walk')
        for case in (dict(phase=4), dict(phase=5), dict(replaced=True), dict(member=False),
                     dict(current=-1), dict(current=1), dict(path=False), dict(point=False),
                     dict(mode=1), dict(mode=2), dict(sync=True), dict(held=True),
                     dict(fighting=True), dict(moving=True)):
            with self.subTest(case=case):
                self.assertEqual(self.recovery(**case), 'end')


if __name__ == '__main__':
    unittest.main()
