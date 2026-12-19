"""Offline synthetic tests for tools/pilotcheck.py: controller derivation from installed switches (vgate rule),
set_isAI activation transitions vs constructor/vanilla presence, conflicting mod-only execution evidence, empty
resource overrides vs first observed stocks."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import logdata  # noqa: E402
import pilotcheck  # noqa: E402


def prep(*events):
    rows = []
    for i, e in enumerate(events, 1):
        d = dict(e)
        d.setdefault('_line', i)
        d.setdefault('_parse', 'full')
        d.setdefault('t', float(i))
        rows.append(d)
    return logdata.prepare(rows)


def make_launch(controls=None, slot='Harkonnen', start_resources=None, difficulty='Normal'):
    controls = controls or {'Atreides': 'mod', 'Harkonnen': 'mod', 'Smugglers': 'mod', 'Fremen': 'mod'}
    factions = ['Atreides', 'Harkonnen', 'Smugglers', 'Fremen']
    return {
        'status': 'bound',
        'scenario_name': 'enabled',
        'boot_sha256': {'hlboot.dat': 'h1', 'hlbootdx.dat': 'h2'},
        'scenario': {'factions': factions, 'aiDifficulty': difficulty, 'startResources': {} if start_resources is None else start_resources},
        'setup': {
            'factions': factions,
            'slot_faction': slot,
            'controls': controls,
            'difficulty': f'{difficulty} (allFactionsNewGame); the slot faction reads Medium after `ai true`',
            'start_resources': {} if start_resources is None else start_resources,
            'blocked_victories': [],
            'enabled_victories': ['Hegemony', 'Political', 'Economy', 'Supremacy'],
        },
    }


def make_boots(vanilla=(), extra_boot_vanilla=None):
    v1 = list(vanilla)
    v2 = list(vanilla) if extra_boot_vanilla is None else list(extra_boot_vanilla)
    return {
        'hlboot.dat': {'patched': 'h1', 'patches': ['ai-log'], 'switches': {'VANILLA_FACTIONS': v1} if v1 else {}},
        'hlbootdx.dat': {'patched': 'h2', 'patches': ['ai-log'], 'switches': {'VANILLA_FACTIONS': v2} if v2 else {}},
    }


def set_ai(f, val, g=0.0, src='Player.__constructor__'):
    return {'e': 'call', 'fn': 'Faction.set_isAI', 'f': f, 'src': src, 'a1': val, 'r': val, 'g': g}


def snap(f, g=0.0, sol=1000.0, pc=500.0, mp=160.0, au=60.0, inf=50.0):
    return {'e': 'snap', 'f': f, 'g': g, 'sol': sol, 'pc': pc, 'mp': mp, 'au': au, 'inf': inf}


def statuses(checks):
    return {c['check']: c for c in checks}


class PilotCheckTests(unittest.TestCase):
    def test_constructor_and_activation_transitions_verify_ai_control(self):
        rows = prep(
            set_ai('Harkonnen', False, 0.0, 'Player.__constructor__'),
            set_ai('Atreides', True, 0.0, 'Player.__constructor__'),
            set_ai('Smugglers', True, 0.0, 'Player.__constructor__'),
            set_ai('Fremen', True, 0.0, 'Player.__constructor__'),
            set_ai('Harkonnen', True, 2.0, '<none>'),
            set_ai('Atreides', True, 2.0, '<none>'),
            set_ai('Smugglers', True, 2.0, '<none>'),
            set_ai('Fremen', True, 2.0, '<none>'),
            snap('Harkonnen', 0.0),
            snap('Atreides', 0.0),
            snap('Smugglers', 0.0),
            snap('Fremen', 0.0, inf=0.0),
        )
        res = statuses(pilotcheck.check(rows, make_launch(), make_boots()))
        self.assertEqual(res['controls']['status'], 'ok')
        self.assertIn('False->True@g2', res['controls']['detail'])

    def test_bare_set_isai_presence_without_bool_does_not_pass(self):
        rows = prep(
            {'e': 'call', 'fn': 'Faction.set_isAI', 'f': 'Atreides', 'g': 0.0},
            {'e': 'call', 'fn': 'Faction.set_isAI', 'f': 'Harkonnen', 'g': 0.0},
            {'e': 'call', 'fn': 'Faction.set_isAI', 'f': 'Smugglers', 'g': 0.0},
            {'e': 'call', 'fn': 'Faction.set_isAI', 'f': 'Fremen', 'g': 0.0},
        )
        res = statuses(pilotcheck.check(rows, make_launch(), make_boots()))
        self.assertNotEqual(res['controls']['status'], 'ok')
        self.assertEqual(res['controls']['status'], 'unknown')

    def test_slot_never_activated_after_constructor_false_is_mismatch(self):
        rows = prep(
            set_ai('Harkonnen', False, 0.0, 'Player.__constructor__'),
            set_ai('Atreides', True, 0.0, 'Player.__constructor__'),
            set_ai('Smugglers', True, 0.0, 'Player.__constructor__'),
            set_ai('Fremen', True, 0.0, 'Player.__constructor__'),
        )
        res = statuses(pilotcheck.check(rows, make_launch(), make_boots()))
        self.assertEqual(res['controls']['status'], 'mismatch')
        self.assertIn('final set_isAI is false', res['controls']['detail'])

    def test_deactivation_after_activation_is_flagged(self):
        rows = prep(
            set_ai('Harkonnen', True, 0.0, 'Player.__constructor__'),
            set_ai('Atreides', True, 0.0, 'Player.__constructor__'),
            set_ai('Smugglers', True, 0.0, 'Player.__constructor__'),
            set_ai('Fremen', True, 0.0, 'Player.__constructor__'),
            set_ai('Atreides', False, 120.0, '<none>'),
        )
        res = statuses(pilotcheck.check(rows, make_launch(), make_boots()))
        self.assertEqual(res['controls']['status'], 'mismatch')
        self.assertIn('final set_isAI is false', res['controls']['detail'])

    def test_installed_switches_must_match_launch_and_each_other(self):
        rows = prep(
            set_ai('Harkonnen', True, 0.0), set_ai('Atreides', True, 0.0),
            set_ai('Smugglers', True, 0.0), set_ai('Fremen', True, 0.0),
        )
        # Installed boots have vanilla seats, launch says all mod.
        res = statuses(pilotcheck.check(rows, make_launch(), make_boots(vanilla=['Atreides'])))
        self.assertEqual(res['controls']['status'], 'mismatch')
        self.assertIn('installed switches imply', res['controls']['detail'])
        # Boots disagree with each other.
        res2 = statuses(pilotcheck.check(rows, make_launch(), make_boots(vanilla=['Atreides'], extra_boot_vanilla=[])))
        self.assertEqual(res2['controls']['status'], 'mismatch')
        self.assertIn('disagree on VANILLA_FACTIONS', res2['controls']['detail'])

    def test_vanilla_seat_emitting_mod_only_event_is_flagged_as_conflict(self):
        controls = {'Atreides': 'vanilla', 'Harkonnen': 'mod', 'Smugglers': 'vanilla', 'Fremen': 'vanilla'}
        rows = prep(
            set_ai('Harkonnen', False, 0.0, 'Player.__constructor__'),
            set_ai('Atreides', True, 0.0, 'Player.__constructor__'),
            set_ai('Smugglers', True, 0.0, 'Player.__constructor__'),
            set_ai('Fremen', True, 0.0, 'Player.__constructor__'),
            set_ai('Harkonnen', True, 2.0, '<none>'),
            {'e': 'vplan', 'f': 'Atreides', 'en': 7.0, 'g': 30.0},
            {'e': 'raid', 'f': 'Harkonnen', 'g': 40.0},
        )
        res = statuses(pilotcheck.check(rows, make_launch(controls=controls), make_boots(vanilla=['Atreides', 'Smugglers', 'Fremen'])))
        self.assertEqual(res['controls']['status'], 'mismatch')
        self.assertIn('mod-only events seen on vanilla seat', res['controls']['detail'])
        self.assertIn('Atreides', res['controls']['detail'])
        self.assertIn('vplan', res['controls']['detail'])

    def test_vanilla_seat_without_mod_events_passes_with_set_isai_true(self):
        controls = {'Atreides': 'vanilla', 'Harkonnen': 'mod', 'Smugglers': 'vanilla', 'Fremen': 'vanilla'}
        rows = prep(
            set_ai('Harkonnen', False, 0.0, 'Player.__constructor__'),
            set_ai('Atreides', True, 0.0, 'Player.__constructor__'),
            set_ai('Smugglers', True, 0.0, 'Player.__constructor__'),
            set_ai('Fremen', True, 0.0, 'Player.__constructor__'),
            set_ai('Harkonnen', True, 2.0, '<none>'),
            {'e': 'vplan', 'f': 'Harkonnen', 'en': 7.0, 'g': 30.0},
        )
        res = statuses(pilotcheck.check(rows, make_launch(controls=controls), make_boots(vanilla=['Atreides', 'Smugglers', 'Fremen'])))
        self.assertEqual(res['controls']['status'], 'ok')

    def test_empty_resource_overrides_report_engine_start_and_separate_first_stocks(self):
        rows = prep(
            snap('Harkonnen', 0.0, sol=1000.0, pc=500.0, mp=160.0, au=60.0, inf=50.0),
            snap('Fremen', 0.0, sol=1000.0, pc=500.0, mp=160.0, au=60.0, inf=0.0),
        )
        res = statuses(pilotcheck.check(rows, make_launch(start_resources={}), make_boots()))
        self.assertEqual(res['start resources']['status'], 'ok')
        self.assertIn('engine-supplied start', res['start resources']['detail'])
        self.assertEqual(res['first observed stocks']['status'], 'ok')
        self.assertIn('Harkonnen@g0', res['first observed stocks']['detail'])
        self.assertIn('Solari=1000.0', res['first observed stocks']['detail'])
        self.assertIn('Fremen@g0', res['first observed stocks']['detail'])

    def test_missing_start_resources_key_stays_unknown(self):
        launch = make_launch(start_resources={})
        launch['setup']['start_resources'] = None
        rows = prep(snap('Harkonnen', 0.0))
        res = statuses(pilotcheck.check(rows, launch, make_boots()))
        self.assertEqual(res['start resources']['status'], 'unknown')
        self.assertEqual(res['first observed stocks']['status'], 'ok')


if __name__ == '__main__':
    unittest.main()
