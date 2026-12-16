# Unattended testbed match: launch through Steam, O (start), P (all AI), Tab (view off our faction),
# F10 (speed x4), run for -Minutes, then close the game normally (prefs.sav is rewritten on exit). -LateMin > 0: press L
# (a scenario's mid-match macro, e.g. the late scenario's hegemony boost) that many minutes after the start.
# Keys: -InputMode post (default) sends WM_KEYDOWN/WM_KEYUP to the game's own window handle with PostMessage: no
# foreground change, no keybd_event, so the user's keyboard and mouse stay theirs and several games can run at once
# (-ProcId picks the instance, -GameDir its folder). -InputMode fg is the old path (Alt tap + SetForegroundWindow +
# keybd_event with scan codes). The script never moves or clicks the mouse.
# -LateMin is real minutes; -LateGame > 0 (game s) presses L when the live log reaches that game time instead (mod.py
# sets it when the scenario has a `speed` other than 4, so the boost keeps its game minute).
param([double]$Minutes = 17, [int]$MenuSec = 14, [int]$LoadSec = 28, [double]$LateMin = 0, [double]$LateGame = 0,
      [ValidateSet('post', 'fg')][string]$InputMode = 'post', [int]$ProcId = 0, [string]$GameDir = '')
Add-Type @'
using System; using System.Runtime.InteropServices;
public class K {
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, UIntPtr extra);
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint msg, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
  // what a real key press delivers: lParam = repeat 1 | scan << 16, key-up adds bit 30 (was down) and bit 31 (released);
  // F10 (and Alt combos) arrive as the SYS message pair, as from a keyboard
  public static void Post(IntPtr h, byte vk, byte scan, bool sys) {
    uint down = 1u | ((uint)scan << 16), up = down | (1u << 30) | (1u << 31);
    PostMessage(h, sys ? 0x104u : 0x100u, (IntPtr)vk, (IntPtr)(int)down); System.Threading.Thread.Sleep(60);
    PostMessage(h, sys ? 0x105u : 0x101u, (IntPtr)vk, (IntPtr)(int)up);
  }
  public static void Tap(byte vk, byte scan) {
    keybd_event(vk, scan, 0x8, UIntPtr.Zero); System.Threading.Thread.Sleep(60);
    keybd_event(vk, scan, 0x8 | 0x2, UIntPtr.Zero);
  }
}
'@
function Log($m) { Write-Output ("[{0}] {1}" -f (Get-Date -Format HH:mm:ss), $m) }
function Game { Get-Process D4X -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 -and ($ProcId -eq 0 -or $_.Id -eq $ProcId) } | Select-Object -First 1 }
function Focus {
  $p = Game
  if (-not $p) { Log 'D4X not running'; exit 1 }
  $h = $p.MainWindowHandle
  [K]::keybd_event(0x12, 0x38, 0, [UIntPtr]::Zero); [K]::keybd_event(0x12, 0x38, 2, [UIntPtr]::Zero)  # Alt tap lifts the foreground lock
  [K]::ShowWindow($h, 9) | Out-Null; [K]::SetForegroundWindow($h) | Out-Null
  Start-Sleep -Milliseconds 400
  if ([K]::GetForegroundWindow() -ne $h) { Log 'WARN: game window not in front' }
}
function Press($name, $vk, $scan) {
  if ($InputMode -eq 'fg') { Focus; [K]::Tap($vk, $scan) }
  else {
    $p = Game
    if (-not $p) { Log 'D4X not running'; exit 1 }
    $h = $p.MainWindowHandle
    if ([K]::IsIconic($h)) { [K]::ShowWindow($h, 4) | Out-Null }  # SW_SHOWNOACTIVATE: restore without taking focus
    [K]::Post($h, $vk, $scan, $vk -eq 0x79)
  }
  Log "pressed $name ($InputMode)"
}

if (-not (Game)) {
  Start-Process 'steam://rungameid/1605220'; Log 'launched through Steam'
  $t = 0; while (-not (Game) -and $t -lt 180) { Start-Sleep 2; $t += 2 }
  if (-not (Game)) { Log 'game window never appeared'; exit 1 }
  Log "window up after $t s, waiting $MenuSec s for the main menu"; Start-Sleep $MenuSec
}
Press 'O' 0x4F 0x18
Log "waiting $LoadSec s for the match to load"; Start-Sleep $LoadSec
Press 'P' 0x50 0x19
Start-Sleep 2
Press 'Tab' 0x09 0x0F
Start-Sleep 1
Press 'F10' 0x79 0x44
$start = Get-Date
Log "running $Minutes min"
# the L macro's effect, read from the live game.log (testbed ai-log): the largest hegemony in the bthreat rows after
# the press; -1 = no rows yet (no retry on that: a log that isn't live must not get L pressed twice)
if (-not $GameDir) { $GameDir = Split-Path (Split-Path $PSScriptRoot) }
$gameLog = Join-Path $GameDir 'game.log'
function MaxHeg($since) {
  try {
    $fs = [IO.File]::Open($gameLog, 'Open', 'Read', 'ReadWrite')
    $n = [Math]::Min($fs.Length, 3MB); $fs.Seek(-$n, 'End') | Out-Null
    $buf = New-Object byte[] $n; $fs.Read($buf, 0, $n) | Out-Null; $fs.Close()
    $txt = [Text.Encoding]::UTF8.GetString($buf)
  } catch { return -1 }
  $best = -1
  foreach ($m in [regex]::Matches($txt, 'e : bthreat, f : \w+, h : ([0-9.]+),.*?, g : ([0-9.]+)')) {
    if ([double]$m.Groups[2].Value -gt $since) { $best = [Math]::Max($best, [double]$m.Groups[1].Value) }
  }
  return $best
}
function LastG {
  try {
    $fs = [IO.File]::Open($gameLog, 'Open', 'Read', 'ReadWrite')
    $n = [Math]::Min($fs.Length, 200KB); $fs.Seek(-$n, 'End') | Out-Null
    $buf = New-Object byte[] $n; $fs.Read($buf, 0, $n) | Out-Null; $fs.Close()
    $ms = [regex]::Matches([Text.Encoding]::UTF8.GetString($buf), ', g : ([0-9.]+)\}')
    if ($ms.Count -gt 0) { return [double]$ms[$ms.Count - 1].Groups[1].Value }
  } catch {}
  return -1
}
# posted keys can't be confirmed from the sender: the match is live when game.log is being written. Not live 40 s after
# the first F10 -> say so, and when the keys were posted press the start sequence again the old way (-InputMode fg).
function LogLive { try { return ((Get-Date) - (Get-Item $gameLog).LastWriteTime).TotalSeconds -lt 30 } catch { return $false } }
Start-Sleep 40
if (-not (LogLive)) {
  Log "WARN: game.log not written in the last 30 s after P/Tab/F10 (input mode $InputMode)"
  if ($InputMode -eq 'post') {
    $InputMode = 'fg'; Log 'falling back to foreground keys for the rest of the match'
    Press 'P' 0x50 0x19; Start-Sleep 2; Press 'Tab' 0x09 0x0F; Start-Sleep 1; Press 'F10' 0x79 0x44
  }
}
$lateDone = $false; $lateTries = 0; $lateG = -1; $lateAt = $null; $lastSpeed = Get-Date
while (((Get-Date) - $start).TotalMinutes -lt $Minutes) {
  Start-Sleep 15
  $lateNow = ((Get-Date) - $start).TotalMinutes -ge $LateMin
  if ($LateGame -gt 0) { $lateNow = ((LastG) -ge $LateGame) -or (((Get-Date) - $start).TotalMinutes -ge $LateMin * 2) }
  if ($LateMin -gt 0 -and -not $lateDone -and $lateNow) {
    $lateG = LastG; Press 'L' 0x4C 0x26; Start-Sleep 1; Press 'F10' 0x79 0x44; $lateTries++; $lateDone = $true; $lateAt = Get-Date
  }
  # the press can miss (2026-10-24 17:30: nobody passed 14k, no leader all match): 90 s later no faction near the
  # boosted level (>= 25000) in fresh threat rows (90 s: the rows are throttled and 45 s saw none) -> press again, at most 3 presses
  if ($lateAt -and $lateTries -lt 3 -and ((Get-Date) - $lateAt).TotalSeconds -ge 90) {
    $h = MaxHeg $lateG
    if ($h -ge 25000) { Log "late boost seen (max hegemony $h)"; $lateAt = $null }
    elseif ($h -lt 0) { Log 'late boost: no threat rows after the press, not retrying'; $lateAt = $null }
    else { Log "late boost missing (max hegemony $h): pressing L again"; $lateG = LastG; Press 'L' 0x4C 0x26; Start-Sleep 1; Press 'F10' 0x79 0x44; $lateTries++; $lateAt = Get-Date }
  }
  # speed x4 again every minute (idempotent macro): match 33 (2026-10-25 02:18) stayed at x1 after the L press
  # (36 game min in 18 real, the match before 67)
  if (((Get-Date) - $lastSpeed).TotalSeconds -ge 60) { Press 'F10' 0x79 0x44; $lastSpeed = Get-Date }
  if (-not (Game)) { Log ("game gone after {0:n1} min (crash?)" -f ((Get-Date) - $start).TotalMinutes); exit 2 }
}
$p = Game
Log ("ran {0:n1} min, closing" -f ((Get-Date) - $start).TotalMinutes)
$p.CloseMainWindow() | Out-Null
if ($p.WaitForExit(30000)) { Log 'closed normally' } else { Stop-Process -Id $p.Id -Force; Log 'no exit in 30 s: killed' }
