import unittest

import razecheck as rc

BASE = {'id': 100.0, 'k': 'Arrakeen', 'o': 'Atreides', 'p': None, 'x': 1000.0, 'y': 1000.0}
VILLAGE = {'id': 707.0, 'k': 'Village', 'o': 'Atreides', 'p': 'Eydalus', 'x': 1000.0, 'y': 1200.0}


def army(i, x=1000.0, y=1100.0, o='Fremen'):
    return {'id': float(i), 'k': 'F_Trooper', 'o': o, 'p': None, 'x': x, 'y': y}


def enemy(i, x=1000.0, y=1050.0):
    return {'id': float(i), 'k': 'A_Trooper', 'o': 'Atreides', 'p': None, 'x': x, 'y': y}


def grade_one(events, name):
    rows = [r for r in rc.grade(events) if r['check'].startswith(name)]
    assert len(rows) == 1, rows
    return rows[0]


def direct(g, f='Fremen', hp=100.0):
    return {'e': 'bcamp', 'f': f, 'act': 'direct', 'tgt': BASE, 'hp': hp, 'g': g}


def cmd(g, a, k, tgt=None, f='Fremen', **kw):
    e = {'e': 'dact', 'a': a, 'k': k, 'src': 'bkcamp.build_bk_campaign', 'f': f, 'g': g}
    if tgt is not None:
        e['tgt'] = tgt
    e.update(kw)
    return e


class OneWaveObjective(unittest.TestCase):
    def test_wave_on_one_target_passes(self):
        ev = [direct(100), cmd(100, army(1), 'ArmyFight', enemy(9)), cmd(100, army(2), 'ArmyFight', enemy(9))]
        r = grade_one(ev, 'One wave')
        self.assertEqual(r['verdict'], 'pass')
        self.assertIn('base damage improves', r['ungraded'][0])

    def test_split_wave_fails(self):
        ev = [direct(100), cmd(100, army(1), 'ArmyFight', enemy(9)), cmd(100, army(2), 'ArmySiege', BASE)]
        r = grade_one(ev, 'One wave')
        self.assertEqual(r['verdict'], 'fail')
        self.assertIn('2 targets', r['evidence'])

    def test_army_walking_at_base_while_wave_fights_elsewhere_fails(self):
        ev = [direct(100), cmd(100, army(1), 'ArmyFight', enemy(9, y=1250)),
              cmd(100, army(2, y=1300), 'Move', requestedX=1000.0, requestedY=1010.0)]
        self.assertEqual(grade_one(ev, 'One wave')['verdict'], 'fail')

    def test_walking_to_the_objective_passes(self):
        ev = [direct(100), cmd(100, army(1), 'ArmyFight', enemy(9, y=1250)),
              cmd(100, army(2, y=1300), 'Move', requestedX=1000.0, requestedY=1240.0)]
        self.assertEqual(grade_one(ev, 'One wave')['verdict'], 'pass')

    def test_no_raze_pass_is_no_data(self):
        self.assertEqual(grade_one([cmd(100, army(1), 'ArmyFight', enemy(9))], 'One wave')['verdict'], 'no-data')


def field(g, tid, f='Fremen'):
    return {'e': 'bcamp', 'f': f, 'act': 'field', 'tgt': enemy(tid), 'pw': 1.0, 'g': g}


class FieldHysteresis(unittest.TestCase):
    def test_sticky_target_passes(self):
        ev = [field(100, 7), field(130, 7), field(160, 7), field(190, 7)]
        self.assertEqual(grade_one(ev, 'Field hysteresis')['verdict'], 'pass')

    def test_flip_within_a_minute_fails(self):
        ev = [field(100, 7), field(130, 8), field(160, 7)]
        r = grade_one(ev, 'Field hysteresis')
        self.assertEqual(r['verdict'], 'fail')
        self.assertIn('g=100->130', r['evidence'])

    def test_flip_after_a_minute_passes(self):
        ev = [field(100, 7), field(130, 7), field(165, 8)]
        self.assertEqual(grade_one(ev, 'Field hysteresis')['verdict'], 'pass')

    def test_drop_and_retake_inside_a_minute_fails(self):
        ev = [field(100, 7), field(150, 7)]   # a 50 s gap: dropped and taken again
        self.assertEqual(grade_one(ev, 'Field hysteresis')['verdict'], 'fail')

    def test_no_field_rows_is_no_data(self):
        self.assertEqual(grade_one([], 'Field hysteresis')['verdict'], 'no-data')

    def test_a_new_target_after_a_kill_is_no_flip(self):
        dead = {'e': 'bcamp', 'f': 'Fremen', 'act': 'fdrop', 'tgt': enemy(7), 'why': 'dead', 'g': 120}
        r = grade_one([field(100, 7), dead, field(130, 8)], 'Field hysteresis')
        self.assertEqual(r['verdict'], 'pass')
        self.assertIn('1 more after a kill', r['evidence'])

    def test_a_fog_drop_is_still_a_flip(self):
        fog = {'e': 'bcamp', 'f': 'Fremen', 'act': 'fdrop', 'tgt': enemy(7), 'why': 'fog', 'g': 120}
        self.assertEqual(grade_one([field(100, 7), fog, field(130, 8)], 'Field hysteresis')['verdict'], 'fail')


def fights(g, targets, f='Fremen'):
    return [cmd(g, army(i + 1, x=500.0 + i), 'ArmyFight', enemy(t), f=f) for i, t in enumerate(targets)]


class FocusFire(unittest.TestCase):
    def test_concentrated_passes(self):
        ev = fights(100, [9, 9, 9]) + fights(120, [9, 9, 10])
        r = grade_one(ev, 'Focus fire')
        self.assertEqual(r['verdict'], 'pass')
        self.assertIn('enemy losses improve', r['ungraded'][0])

    def test_scattered_fails(self):
        ev = fights(100, [1, 2, 3, 4]) + fights(120, [5, 6, 7])
        self.assertEqual(grade_one(ev, 'Focus fire')['verdict'], 'fail')

    def test_trap_fails_even_when_concentrated(self):
        ev = fights(100, [9, 9, 9]) + [{'e': 'trap', 'src': 'micro', 'err': 'x', 'g': 101}]
        r = grade_one(ev, 'Focus fire')
        self.assertEqual(r['verdict'], 'fail')
        self.assertIn('trap src micro', r['evidence'])

    def test_too_few_attackers_is_no_data(self):
        self.assertEqual(grade_one(fights(100, [1, 2]), 'Focus fire')['verdict'], 'no-data')


def turocc(g, f='Fremen'):
    return {'e': 'bcamp', 'f': f, 'act': 'turocc', 'tgt': VILLAGE, 'r': 'Success', 'g': g}


def field_at(g, y, f='Fremen'):
    return {'e': 'bcamp', 'f': f, 'act': 'field', 'tgt': enemy(7, y=y), 'pw': 1.0, 'g': g}


class TurretGuard(unittest.TestCase):
    def test_occupation_completes_with_field_army_away_passes(self):
        owned = dict(VILLAGE, o='Fremen')
        ev = [field_at(95, 1000.0), turocc(100),
              {'e': 'end', 'f': 'Fremen', 'type': 'Military', 'sa': 'Annex', 'tgt': owned, 'why': 'Success', 'g': 150}]
        self.assertEqual(grade_one(ev, 'Turret guard')['verdict'], 'pass')

    def test_owner_flip_counts_as_completion(self):
        owned = dict(VILLAGE, o='Fremen')
        ev = [field_at(95, 1000.0), turocc(100), {'e': 'bcamp', 'f': 'Fremen', 'act': 'turret', 'tgt': owned, 'g': 140}]
        self.assertEqual(grade_one(ev, 'Turret guard')['verdict'], 'pass')

    def test_never_completed_fails(self):
        ev = [field_at(95, 1000.0), turocc(100),
              {'e': 'bcamp', 'f': 'Fremen', 'act': 'turret', 'tgt': VILLAGE, 'g': 300}]
        r = grade_one(ev, 'Turret guard')
        self.assertEqual(r['verdict'], 'fail')
        self.assertIn('not completed', r['evidence'])

    def test_abandoned_fails(self):
        ev = [field_at(95, 1000.0), turocc(100),
              {'e': 'end', 'f': 'Fremen', 'type': 'Military', 'sa': 'Annex', 'tgt': VILLAGE, 'why': 'Cancel', 'g': 130}]
        r = grade_one(ev, 'Turret guard')
        self.assertEqual(r['verdict'], 'fail')
        self.assertIn('ABANDONED', r['evidence'])

    def test_field_army_inside_guard_radius_is_no_data(self):
        ev = [field_at(95, 1150.0), turocc(100)]
        self.assertEqual(grade_one(ev, 'Turret guard')['verdict'], 'no-data')

    def test_log_ending_inside_the_window_is_no_data(self):
        ev = [field_at(95, 1000.0), turocc(100), {'e': 'bcamp', 'f': 'Fremen', 'act': 'turret', 'tgt': VILLAGE, 'g': 110}]
        self.assertEqual(grade_one(ev, 'Turret guard')['verdict'], 'no-data')


def cast(g, base=BASE):
    return {'e': 'opcast', 'f': 'Fremen', 'op': 'MDefenseSabotage', 'why': 'basekill', 's': base, 'g': g}


def hp_row(g, hp):
    return {'e': 'bcamp', 'f': 'Fremen', 'act': 'state', 'tgt': BASE, 'hp': hp, 'g': g}


class DefenseBreaches(unittest.TestCase):
    def test_cast_at_attack_with_faster_damage_passes(self):
        ev = [hp_row(0, 100), hp_row(90, 99), direct(200, hp=99), cast(205), hp_row(250, 90), hp_row(320, 80)]
        r = grade_one(ev, 'Defense Breaches')
        self.assertEqual(r['verdict'], 'pass')
        self.assertIn('%/min', r['evidence'])

    def test_cast_without_attack_fails(self):
        r = grade_one([cast(205), hp_row(0, 100)], 'Defense Breaches')
        self.assertEqual(r['verdict'], 'fail')
        self.assertIn('no attack on the base', r['evidence'])

    def test_damage_not_faster_fails(self):
        ev = [hp_row(100, 100), hp_row(190, 80), direct(200, hp=80), cast(205), hp_row(250, 79), hp_row(320, 78)]
        self.assertEqual(grade_one(ev, 'Defense Breaches')['verdict'], 'fail')

    def test_unmeasurable_rate_is_no_data(self):
        ev = [direct(200), cast(205)]
        r = grade_one(ev, 'Defense Breaches')
        self.assertEqual(r['verdict'], 'no-data')
        self.assertIn('coincides', r['evidence'])

    def test_no_cast_is_no_data(self):
        self.assertEqual(grade_one([direct(200)], 'Defense Breaches')['verdict'], 'no-data')


def farstage(g, f='Fremen'):
    return {'e': 'bcamp', 'f': f, 'act': 'farstage', 'tgt': BASE, 'g': g}


class FarMembers(unittest.TestCase):
    def test_far_member_staging_passes(self):
        far = army(1, x=1000.0, y=2000.0)
        ev = [farstage(100), {'e': 'bcamp', 'f': 'Fremen', 'act': 'muster', 'tgt': BASE, 'g': 100},
              cmd(100, far, 'Move', requestedX=1000.0, requestedY=1900.0)]
        r = grade_one(ev, 'Far members')
        self.assertEqual(r['verdict'], 'pass')
        self.assertIn('1 with a muster/foot row', r['evidence'])

    def test_far_army_walking_at_base_fails(self):
        far = army(1, x=1000.0, y=2000.0)
        ev = [farstage(100), cmd(100, far, 'Move', requestedX=1000.0, requestedY=1100.0)]
        r = grade_one(ev, 'Far members')
        self.assertEqual(r['verdict'], 'fail')
        self.assertIn('1 lone walks', r['evidence'])

    def test_far_army_sieging_the_base_fails(self):
        far = army(1, x=1000.0, y=2000.0)
        ev = [farstage(100), cmd(100, far, 'ArmySiege', BASE)]
        self.assertEqual(grade_one(ev, 'Far members')['verdict'], 'fail')

    def test_near_army_at_base_is_fine(self):
        ev = [farstage(100), cmd(100, army(1, y=1100.0), 'ArmySiege', BASE)]
        self.assertEqual(grade_one(ev, 'Far members')['verdict'], 'pass')

    def test_no_farstage_is_no_data(self):
        self.assertEqual(grade_one([], 'Far members')['verdict'], 'no-data')


def latch(g, f='Fremen'):
    return {'e': 'bcamp', 'f': f, 'act': 'latch', 'tgt': BASE, 'd': 90.0, 'army': army(1), 'g': g}


def hp_row(g, hp, f='Fremen'):
    return direct(g, f=f, hp=hp)


def latched_match(on_base, off_base, hp_latched, f='Fremen'):
    ev = [hp_row(0, 100.0, f), hp_row(60, 99.0, f), latch(100, f)]
    ev += [cmd(110 + i, army(1), 'ArmySiege', BASE, f=f) for i in range(on_base)]
    ev += [cmd(110 + on_base + i, army(1), 'ArmyFight', enemy(9), f=f) for i in range(off_base)]
    ev += [hp_row(100, 99.0, f), hp_row(160, hp_latched, f), {'e': 'bcamp', 'f': f, 'act': 'state', 'ph': 3, 'tgt': BASE, 'g': 160}]
    return ev


class BaseLatch(unittest.TestCase):
    def test_no_latch_row_is_no_data(self):
        self.assertEqual(grade_one([direct(100)], 'Base latch')['verdict'], 'no-data')

    def test_latched_on_base_and_damaging_passes(self):
        r = grade_one(latched_match(9, 1, 90.0), 'Base latch')
        self.assertEqual(r['verdict'], 'pass')
        self.assertIn('9/10 on base', r['evidence'])
        self.assertIn('latched 9.00%/min', r['evidence'])
        self.assertIn('g=100-119', r['evidence'])
        self.assertIn('unlatched 3.04%/min', r['evidence'])

    def test_commands_drifting_off_the_base_fail(self):
        r = grade_one(latched_match(5, 5, 90.0), 'Base latch')
        self.assertEqual(r['verdict'], 'fail')
        self.assertIn('5 of 10 commands off the base', r['evidence'])

    def test_no_faster_damage_than_unlatched_fails(self):
        r = grade_one(latched_match(10, 0, 99.0), 'Base latch')
        self.assertEqual(r['verdict'], 'fail')
        self.assertIn('no faster latched', r['evidence'])

    def test_move_near_base_counts_as_on_base(self):
        ev = latched_match(8, 0, 90.0) + [cmd(125, army(2), 'Move', requestedX=1000.0, requestedY=1020.0),
                                          cmd(126, army(2), 'Move', requestedX=1000.0, requestedY=1600.0)]
        self.assertIn('9/10 on base', grade_one(ev, 'Base latch')['evidence'])

    def test_commands_after_the_go_ends_are_not_counted(self):
        ev = latched_match(9, 1, 90.0) + [{'e': 'bcamp', 'f': 'Fremen', 'act': 'phase', 'from': 2, 'to': 3, 'tgt': BASE, 'g': 130}]
        ev += [cmd(135, army(1), 'ArmyFight', enemy(9))] * 20
        self.assertIn('9/10 on base', grade_one(ev, 'Base latch')['evidence'])

    def test_no_hp_rows_leaves_damage_ungraded(self):
        ev = [latch(100), cmd(110, army(1), 'ArmySiege', BASE)]
        r = grade_one(ev, 'Base latch')
        self.assertEqual(r['verdict'], 'pass')
        self.assertIn('base damage while latched', r['ungraded'][0])


class FieldRatio(unittest.TestCase):
    def test_ratio_distribution_by_take_and_drop_reason(self):
        f1 = dict(field(100, 7), ratio=20.0)
        f2 = dict(field(200, 8), ratio=60.0)
        drop = {'e': 'bcamp', 'f': 'Fremen', 'act': 'fdrop', 'tgt': enemy(7), 'why': 'bar', 'ratio': 25.0, 'g': 150}
        ev = grade_one([f1, drop, f2], 'Field hysteresis')['evidence']
        self.assertIn('take ratio n=2 20/60/60', ev)
        self.assertIn('fdrop bar ratio n=1 25/25/25', ev)

    def test_rows_without_ratio_add_nothing(self):
        self.assertNotIn('ratio', grade_one([field(100, 7)], 'Field hysteresis')['evidence'])


class Grade(unittest.TestCase):
    def test_seven_checks_in_table_order(self):
        names = [r['check'] for r in rc.grade([])]
        self.assertEqual(len(names), 7)
        self.assertTrue(names[0].startswith('One wave') and names[-1] == 'Base latch')
        self.assertTrue(all(r['verdict'] in ('pass', 'fail', 'no-data') for r in rc.grade([])))


if __name__ == '__main__':
    unittest.main()
