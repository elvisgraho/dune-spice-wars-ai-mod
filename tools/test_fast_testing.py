"""Fast-testing levers: scenario `speed`, match.ps1 arguments.
Breakage only (README "What offline tests may check"): a key left off changes nothing, a bad value is refused.
No match, no boot file is written."""
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import mod


def scenario(**over):
    sc = mod.load_scenario('raze')
    sc.update(over)
    return sc


class SpeedKey(unittest.TestCase):
    def test_default_macros_unchanged(self):
        plain = scenario()
        plain.pop('speed', None)
        self.assertEqual(mod.expand_macros(plain), mod.expand_macros(scenario(speed=4)))
        self.assertIn('speed 4', mod.expand_macros(plain)[mod.MACRO_KEYS['F10']])

    def test_speed_replaces_the_x4_command_only(self):
        slots = mod.expand_macros(scenario(speed=8))
        self.assertEqual(slots[mod.MACRO_KEYS['F10']], ['speed 8'])
        self.assertIn('speed 8', slots[mod.MACRO_KEYS['P']])
        self.assertEqual(slots[mod.MACRO_KEYS['F9']], ['speed 2'])
        self.assertFalse(any('speed 4' in c for slot in slots for c in slot))

    def test_bad_speed_refused(self):
        for bad in (0, 0.5, 21, '8', True, None, [8]):
            with self.assertRaises(SystemExit, msg=repr(bad)):
                mod.check_fast_keys(scenario(speed=bad))

    def test_match_args(self):
        base = mod.match_args(scenario(lateMinutes=1), 10)
        self.assertNotIn('-LateGame', base)
        self.assertEqual(base[base.index('-LateMin') + 1], '1.0')
        fast = mod.match_args(scenario(lateMinutes=1, speed=8), 10)
        self.assertEqual(fast[fast.index('-LateMin') + 1], '0.5')
        self.assertIn('-LateGame', fast)
        self.assertNotIn('-InputMode', fast)
        self.assertEqual(mod.match_args(scenario(), 10, fg=True)[-2:], ['-InputMode', 'fg'])

    def test_driver_uses_installed_schedule_until_reinstall(self):
        installed = {'speed': 8, 'lateMinutes': 2}
        for name in ('deleted-bench-run', None):
            state = {'prefs': {'seed': 1}, 'scenario': name,
                     'launch': {'scenario_name': name, 'scenario': installed}}
            self.assertEqual(mod.match_scenario(state), installed)
            state.pop('prefs')
            self.assertEqual(mod.match_scenario(state), {})

    def test_install_requires_confirmed_game_exit(self):
        for rc, stdout in [(0, b'0\r\n'), (0, b'1'), (1, b'0'), (0, b'')]:
            with self.subTest(rc=rc, stdout=stdout), patch.object(mod.subprocess, 'run',
                    return_value=subprocess.CompletedProcess([], rc, stdout)):
                if rc == 0 and stdout.strip() == b'0':
                    mod.require_game_closed()
                else:
                    with self.assertRaises(SystemExit):
                        mod.require_game_closed()

    @unittest.skipUnless(shutil.which('powershell'), 'Windows PowerShell driver')
    def test_start_timeout_and_success_return_only_booleans(self):
        # Load the driver's functions without launching the game or sending input.
        check = r"""
$ErrorActionPreference = 'Stop'
$errors = $null
$tree = [System.Management.Automation.Language.Parser]::ParseFile(
    (Resolve-Path .\match.ps1), [ref]$null, [ref]$errors)
if ($errors) { throw $errors[0] }
$tree.FindAll({param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
    $n.Name -in 'Log','WaitStart'}, $true) | ForEach-Object { . ([scriptblock]::Create($_.Extent.Text)) }
$LoadSec = 0
$result = WaitStart
if ($result -isnot [bool] -or $result) { throw 'Timeout accepted as a start' }
function LastG { 17 }
$LoadSec = 2
$result = WaitStart
if ($result -isnot [bool] -or -not $result) { throw 'Start not confirmed' }
"""
        proc = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', check],
                              cwd=Path(__file__).parent, capture_output=True, text=True, timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('match running', proc.stdout)


if __name__ == '__main__':
    unittest.main()
