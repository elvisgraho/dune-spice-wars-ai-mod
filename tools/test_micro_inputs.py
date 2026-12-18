"""Exercise the emitted micro wrappers against explicit doAction results."""
from types import SimpleNamespace
import unittest

from campaign_probe import Obj, Probe
from rules.micro import FLEE_ARRIVE_R, FLEE_OWN_MAX, FLEE_RESEND_T


class MicroInputTests(unittest.TestCase):
    def setUp(self):
        p = self.p = Probe.shared()
        p.frame = p.frames['_micro_site']
        cx, helpers = p.frame['cx'], p.frame['helpers']
        self.state = Obj(time=100.0)
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=self.state))
        self.fac, self.zone = Obj(kind='Harkonnen'), Obj()
        self.army = Obj(owner=self.fac, zone=self.zone)
        self.focus = self.mapping('ffoc')[self.fac] = {}
        self.sent = []
        p.handlers[helpers['dact_w']] = self.action
        p.handlers[helpers['wormonly']] = p.handlers[helpers['wormnear']] = lambda a: False
        p.handlers[helpers['leave']] = lambda a, e, d: 0  # rules/leave.py: the contact is worth leaving for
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
        # Probe captures only the last _micro_site. Use the same build's labels to find the three wrappers.
        p = self.p
        marker = {'flee': 'fm_d', 'reposition': 'rp_d', 'attack': 'stick'}[site]
        (fid, labels), = [(fid, labels) for fid, (_, labels, _) in p.built.items()
                          if {marker, 'ret'} <= labels.keys()]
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
        self.army.update(posx=5 + 2 * FLEE_ARRIVE_R, posy=4)
        self.assertEqual(self.issue('flee', point, self.failed), self.failed)
        self.issue('reposition', point, None)
        for key in ('fmt', 'fmsent', 'fmx', 'fmy', 'rpt'):
            self.assertNotIn(self.army, self.mapping(key))
        self.issue('attack', enemy, self.ok)
        self.issue('flee', point, self.ok)
        self.assertEqual(self.sent, [point, point, enemy, point])

    def test_two_fights_picks_run_without_trap(self):
        # Smoke only (no choice asserted): a Reposition to a second point and an Attack on a second target while the
        # first is held walk the one-owner paths (rules/micro.py _repos_pre, the structure stick) without a trap.
        a, b = Obj(x=1, y=2), Obj(x=3, y=4)
        self.issue('reposition', a, self.ok)
        self.issue('reposition', b, self.ok)
        self.issue('attack', Obj(), self.ok)
        self.issue('attack', Obj(), self.ok)

    def test_arrival_ends_retreat_ownership_without_losing_the_last_send(self):
        # Supply orders directly. The wrapper must release the completed Move even if the army
        # subsequently leaves the arrival area. No requirement to attack or select a specific target.
        point = Obj(x=0.0, y=0.0)
        away = 2 * FLEE_ARRIVE_R
        self.army.update(posx=away, posy=0.0)
        self.assertEqual(self.issue('flee', point, self.ok), self.ok)
        sent = self.state['time']
        self.state['time'] += min(FLEE_OWN_MAX, FLEE_RESEND_T) / 2
        self.issue('attack', Obj(), self.ok)
        self.assertEqual(self.sent, [point])  # the unfinished retreat still owns movement
        self.army.update(posx=point['x'], posy=point['y'])
        self.issue('attack', Obj(), self.failed)  # arrival holds even if the next command fails
        self.assertNotIn(self.army, self.mapping('fmt'))
        self.assertEqual(self.mapping('fmsent')[self.army], sent)
        if FLEE_RESEND_T > 0:
            count = len(self.sent)
            self.issue('flee', point, self.ok)
            self.assertEqual(len(self.sent), count)
        self.army['posx'] = away
        self.issue('attack', Obj(), self.failed)
        self.assertNotIn(self.army, self.mapping('fmt'))

        # A later accepted Move to the same point starts a new retreat.
        self.state['time'] += FLEE_RESEND_T
        self.assertEqual(self.issue('flee', point, self.ok), self.ok)
        self.assertEqual(self.mapping('fmt')[self.army], self.state['time'])
        self.state['time'] += FLEE_OWN_MAX / 2
        count = len(self.sent)
        self.issue('attack', Obj(), self.ok)
        self.assertEqual(len(self.sent), count)  # ownership can outlast the resend cooldown

    def test_flee_point_already_reached_is_not_sent(self):
        point = Obj(x=0.0, y=0.0)
        self.army.update(posx=FLEE_ARRIVE_R / 4, posy=0.0)
        self.issue('flee', point, self.ok)
        self.assertEqual(self.sent, [])
        self.assertNotIn(self.army, self.mapping('fmt'))
        self.army.update(posx=2 * FLEE_ARRIVE_R)
        self.issue('flee', point, self.ok)
        self.assertEqual(self.sent, [point])

    def test_capture_leash_owns_the_army_until_it_arrives(self):
        # Supply the leash's stamp directly (spos.py); micro's attack must yield whatever the clock says.
        point = Obj(x=0.0, y=0.0)
        self.army.update(posx=2 * FLEE_ARRIVE_R, posy=0.0)
        for key, value in (('clt', self.state['time']), ('clx', 0.0), ('cly', 0.0)):
            self.mapping(key)[self.army] = value
        self.state['time'] += FLEE_OWN_MAX / 2  # well past any send-time window
        self.issue('attack', Obj(), self.ok)
        self.assertEqual(self.sent, [])
        self.army.update(posx=point['x'], posy=point['y'])
        enemy = Obj()
        self.issue('attack', enemy, self.ok)  # arrived: micro fights again
        self.assertEqual(self.sent, [enemy])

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
