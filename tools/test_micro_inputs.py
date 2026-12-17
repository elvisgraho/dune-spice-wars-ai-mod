"""Exercise the emitted micro wrappers against explicit doAction results."""
from types import SimpleNamespace
import unittest

from campaign_probe import Obj, Probe


class MicroInputTests(unittest.TestCase):
    def setUp(self):
        p = self.p = Probe.shared()
        p.frame = p.frames['_our_hold']
        cx, helpers = p.frame['cx'], p.frame['helpers']
        self.state = Obj(time=100.0)
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=self.state))
        self.fac, self.zone = Obj(kind='Harkonnen'), Obj()
        self.army = Obj(owner=self.fac, zone=self.zone)
        self.focus = self.mapping('ffoc')[self.fac] = {}
        self.sent = []
        p.handlers[helpers['dact_w']] = self.action
        p.handlers[helpers['wormonly']] = p.handlers[helpers['wormnear']] = lambda a: False
        ft = p.code.types[cx.fn('ent.Entity.doAction').type.value].definition
        opts = p.code.types[ft.args[2].value].definition
        self.targets = [c.name.resolve(p.code) for c in p.code.types[opts.fields[0].type.value].definition.constructs]
        results = [c.name.resolve(p.code) for c in p.code.types[ft.ret.value].definition.constructs]
        self.ok = results.index('Success')
        self.failed = next(i for i, name in enumerate(results) if name != 'Success')
        # Skip diagnostic formatting on the duplicate and switch paths.
        for key in ('askip', 'astick', 'adbg', 'focus', 'fskip'):
            self.mapping(key)[self.army] = self.state['time']

    def mapping(self, key):
        return self.p.maps[self.p.map_ids[key]]

    def action(self, army, kind, opts, fac):
        self.sent.append(opts['actionTarget'][1])
        return self.result

    def issue(self, site, target, result):
        # Probe captures only the last _our_hold. Use the same build's labels to find all three bodies.
        p = self.p
        marker = {'flee': 'fm_d', 'reposition': 'rp_d', 'attack': 'stick'}[site]
        (fid, labels), = [(fid, labels) for fid, (_, labels, _) in p.built.items()
                          if {marker, 'chk_d', 'ret'} <= labels.keys()]
        f = p.code.fn(fid)
        p.fb = SimpleNamespace(ops=f.ops, regs=[r.value for r in f.regs], labels=labels)
        kind, tag = ('ArmyFight', 'EEntity') if site == 'attack' else ('Move', 'EWorldPosition')
        opts = Obj(actionTarget=(self.targets.index(tag), target))
        p.regs, p.traps = {0: self.army, 1: kind, 2: opts, 3: self.fac}, []
        self.result = result
        p.run(0, {'ret'})
        self.assertFalse(p.traps)
        return p.regs[f.ops[-1].df['ret'].value]

    def test_failed_moves_do_not_hold_attack_or_suppress_retry(self):
        point, enemy = Obj(x=5, y=4), Obj()
        self.assertEqual(self.issue('flee', point, self.failed), self.failed)
        self.issue('reposition', point, None)
        for key in ('fmt', 'fmsent', 'fmx', 'fmy', 'rpt'):
            self.assertNotIn(self.army, self.mapping(key))
        self.issue('attack', enemy, self.ok)
        self.issue('flee', point, self.ok)
        self.assertEqual(self.sent, [point, point, enemy, point])

    def test_flee_owns_the_army_until_it_arrives(self):
        # The Flee site isn't called while the army walks to its point: the owner is the accepted Move, not a send-time window.
        far, enemy = Obj(x=500, y=400), Obj()
        self.army.update(posx=0.0, posy=0.0)
        self.assertEqual(self.issue('flee', far, self.ok), self.ok)
        self.state['time'] = 110.0  # 10 s on: the old 4 s window had expired and let an ArmyFight through
        self.issue('attack', enemy, self.ok)
        self.assertEqual(self.sent, [far])
        self.army.update(posx=495.0, posy=395.0)  # arrived
        self.issue('attack', enemy, self.ok)
        self.assertEqual(self.sent, [far, enemy])
        # Following the enemy away from the destination must not revive the finished retreat.
        self.army.update(posx=550.0, posy=400.0)
        self.state['time'] = 120.0
        self.issue('attack', enemy, self.ok)
        self.assertEqual(self.sent, [far, enemy, enemy])
        # A new accepted retreat to the same point owns the army again.
        self.issue('flee', far, self.ok)
        self.state['time'] = 127.0
        self.issue('attack', enemy, self.ok)
        self.assertEqual(self.sent, [far, enemy, enemy, far])

    def test_arrival_preserves_the_flee_resend_cooldown(self):
        point, enemy = Obj(x=50, y=40), Obj()
        self.army.update(posx=25.0, posy=40.0)
        self.issue('flee', point, self.ok)
        self.state['time'] += 1.0
        self.army.update(posx=35.0)
        self.issue('attack', enemy, self.ok)
        self.issue('flee', point, self.ok)
        self.assertEqual(self.sent, [point, enemy])
        self.assertNotIn(self.army, self.mapping('fmt'))

    def test_rejected_attack_neither_claims_focus_nor_sticks(self):
        first, second = Obj(), Obj()
        self.issue('attack', first, self.failed)
        self.issue('attack', first, None)
        for key in ('amt', 'amk', 'amg', 'ams'):
            self.assertNotIn(self.army, self.mapping(key))
        self.assertNotIn(self.zone, self.focus)
        self.issue('attack', second, self.ok)
        self.assertEqual(self.sent, [first, first, second])

    def test_invalid_cached_target_cannot_override_a_new_order(self):
        # Supply stale state directly. How the AI chose its last target is outside this check.
        for reason, stale in (('truce', Obj(owner=Obj())), ('lost sight', Obj(visible=False)),
                              ('boarded transport', Obj(isTransported=True))):
            with self.subTest(reason=reason):
                self.focus[self.zone] = stale
                for key, value in (('amg', stale), ('amk', 'ArmyFight'), ('amt', 99.0), ('ams', 99.0)):
                    self.mapping(key)[self.army] = value
                self.sent.clear()
                fresh = Obj()
                self.issue('attack', fresh, self.ok)
                self.assertEqual(self.sent, [fresh])


if __name__ == '__main__':
    unittest.main()
