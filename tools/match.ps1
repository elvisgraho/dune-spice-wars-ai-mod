# Unattended testbed match: launch through Steam, O (start), P (all AI), Tab (view off our faction),
# F10 (speed x4), run for -Minutes, then close the game normally (prefs.sav is rewritten on exit). -LateMin > 0: press L
# (a scenario's mid-match macro, e.g. the late scenario's hegemony boost) that many minutes after the start.
# Keys: -InputMode post (default) sends WM_KEYDOWN/WM_KEYUP to the game's own window handle with PostMessage: no
# foreground change, no keybd_event, so the user's keyboard and mouse stay theirs and several games can run at once
# (-ProcId picks the instance, -GameDir its folder). -InputMode fg is the old path (Alt tap + SetForegroundWindow +
# keybd_event with scan codes). The script never moves or clicks the mouse.
# Checks (exit 3 = the match never started, or P did not make every seat AI; exit 4 = game time froze; 2 = crash):
# P waits for game time > 0 in game.log (-LoadSec = longest wait) and is repeated up to 3 times until every seat's
# Faction.set_isAI true row shows; the late boost is judged by the hegemony delta of the scenario's L macro; a game time
# that stops advancing for 75 s ends the match with the reason. The match ends at the first `win` row (tools/winrow.py): `end: win <victory>
# <faction> g<g> blk<0|1>`, else at the time cap `end: time`.
# A faction that loses its last base (`elim` row, rules/elim.py) is logged (`ELIMINATED: ...`) and the match goes on with the
# rest (the result screen that stops game time is skipped in the testbed); the last faction standing ends it by its `win` row.
# -LateMin is real minutes; -LateGame > 0 (game s) presses L when the live log reaches that game time instead (mod.py
# sets it when the scenario has a `speed` other than 4, so the boost keeps its game minute).
param([double]$Minutes = 17, [int]$MenuSec = 14, [int]$LoadSec = 120, [double]$LateMin = 0, [double]$LateGame = 0,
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
# Keep diagnostics visible to the driver without adding strings to WaitStart / LateGrant results.
function Log($m) { Write-Host ("[{0}] {1}" -f (Get-Date -Format HH:mm:ss), $m) }
function Game {
  Get-Process D4X -ErrorAction SilentlyContinue | Where-Object {
    $_.MainWindowHandle -ne 0 -and ($ProcId -eq 0 -or $_.Id -eq $ProcId) -and $_.Path -eq $gameExe
  } | Select-Object -First 1
}
function Focus {
  $p = Game
  if (-not $p) { Log 'D4X not running'; exit 1 }
  $h = $p.MainWindowHandle
  [K]::keybd_event(0x12, 0x38, 0, [UIntPtr]::Zero); [K]::keybd_event(0x12, 0x38, 2, [UIntPtr]::Zero)  # Alt tap lifts the foreground lock
  [K]::ShowWindow($h, 9) | Out-Null; [K]::SetForegroundWindow($h) | Out-Null
  Start-Sleep -Milliseconds 400
  if ([K]::GetForegroundWindow() -ne $h) { Log 'game window not in front, skipping foreground input'; exit 3 }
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
if (-not $GameDir) { $GameDir = Split-Path (Split-Path $PSScriptRoot) }
$gameExe = (Resolve-Path -LiteralPath (Join-Path $GameDir 'D4X.exe') -ErrorAction Stop).ProviderPath
$python = Join-Path (Split-Path $PSScriptRoot) '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { $python = (Get-Command python.exe -ErrorAction Stop).Source }
$gameLog = Join-Path $GameDir 'game.log'
# D4X.exe memory about once a real minute -> game.memory.json: [real_min, game_s or null, working set MB, private MB]
# (`mod log` copies it into the archive's meta.json; rewritten after every sample so a crashed match keeps its samples)
$memFile = Join-Path $GameDir 'game.memory.json'; $memRows = New-Object System.Collections.Generic.List[string]
function MemSample($realMin, $g) {
  $p = Game
  if (-not $p) { return }
  $inv = [Globalization.CultureInfo]::InvariantCulture
  $gs = if ($g -gt 0) { [string]::Format($inv, '{0:0}', $g) } else { 'null' }
  $memRows.Add([string]::Format($inv, '[{0:0.0},{1},{2:0},{3:0}]', $realMin, $gs, $p.WorkingSet64 / 1MB, $p.PrivateMemorySize64 / 1MB))
  MemFlush
}
function MemFlush { if ($memRows.Count -gt 0) { Set-Content -Path $memFile -Value ('[' + ($memRows -join ',') + ']') -Encoding utf8 } }
function LogLen { try { return (Get-Item $gameLog).Length } catch { return 0 } }
# the log text from byte offset $off (0 when the file is shorter: a new launch recreated it), at most the last $cap bytes
function LogText($off, $cap) {
  try {
    $fs = [IO.File]::Open($gameLog, 'Open', 'Read', 'ReadWrite')
    $from = if ($off -gt $fs.Length) { 0 } else { $off }
    $from = [Math]::Max($from, $fs.Length - $cap); $n = $fs.Length - $from
    $fs.Seek($from, 'Begin') | Out-Null
    $buf = New-Object byte[] $n; $fs.Read($buf, 0, $n) | Out-Null; $fs.Close()
    return [Text.Encoding]::UTF8.GetString($buf)
  } catch { return '' }
}
# game time of the last AIMOD row since $off; -1 = none
function LastG($off = 0) {
  $ms = [regex]::Matches((LogText $off 200KB), ', g : ([0-9.]+)\}')
  if ($ms.Count -gt 0) { return [double]$ms[$ms.Count - 1].Groups[1].Value }
  return -1
}
# end the match with a reason: close the game (killed after 30 s) so a dead match does not run out the clock
function Fail($msg, $code) {
  Log "FAIL: $msg"
  $p = Game
  if ($p) { $p.CloseMainWindow() | Out-Null; if (-not $p.WaitForExit(30000)) { Stop-Process -Id $p.Id -Force; Log 'no exit in 30 s: killed' } else { Log 'game closed' } }
  MemFlush
  exit $code
}

$instance = Game
if (-not $instance) {
  if ($ProcId -ne 0) { Log "D4X process $ProcId has no window for $gameExe"; exit 1 }
  try { Start-Process 'steam://rungameid/1605220' -ErrorAction Stop }
  catch { Log "Steam launch failed: $_"; exit 1 }
  Log 'requested launch through Steam'
  $t = 0; while (-not $instance -and $t -lt 180) { Start-Sleep 2; $t += 2; $instance = Game }
  if (-not $instance) { Log 'game window never appeared'; exit 1 }
  Log "window up after $t s, waiting $MenuSec s for the main menu"; Start-Sleep $MenuSec
}
$ProcId = $instance.Id
Remove-Item -LiteralPath $memFile -ErrorAction SilentlyContinue
$offO = LogLen   # a new match's rows all come after this offset (a fresh launch recreates game.log: LogText then reads from 0)
Press 'O' 0x4F 0x18
# O is confirmed by the match running: game time g > 0 in the live log. P pressed while the match was still loading
# was lost (2026-12-16 19:50: P at real t 45, game time 0 until t 54, Harkonnen stayed human).
function WaitStart {
  Log "waiting up to $LoadSec s for the match to start (game time > 0 in game.log)"
  for ($w = 0; $w -lt $LoadSec; $w += 2) {
    $g = LastG $offO
    if ($g -gt 0) { Log ("match running after {0} s (g {1})" -f $w, $g); return $true }
    Start-Sleep 2
  }
  return $false
}
if (-not (WaitStart)) {
  if ($InputMode -ne 'post') { Fail 'match never started: game time stayed 0 / game.log silent' 3 }
  Log 'WARN: no match start in game.log (posted keys not taken?): falling back to foreground keys for the rest of the match'
  $InputMode = 'fg'; Press 'O' 0x4F 0x18
  if (-not (WaitStart)) { Fail 'match never started: game time stayed 0 / game.log silent' 3 }
}
# P = `ai true` for every seat: the log must show a Faction.set_isAI true row (src not the Player constructor) for each
# seat the Player constructors logged, the human seat included. A press that missed leaves a human seat that waits for
# input at the first council vote (g 600): the game freezes there (2026-12-16 19:50).
$seats = @([regex]::Matches((LogText $offO 8MB), 'fn : Faction\.set_isAI, src : Player\.__constructor__, f : (\w+)') | ForEach-Object { $_.Groups[1].Value } | Select-Object -Unique)
if ($seats.Count -eq 0) { Fail 'no Player constructor set_isAI rows in game.log: cannot confirm P' 3 }
function AiMissing($off) {
  $got = @([regex]::Matches((LogText $off 8MB), 'fn : Faction\.set_isAI, src : (?!Player\.__constructor__)[^,]+, f : (\w+),.*?a1 : true') | ForEach-Object { $_.Groups[1].Value })
  return @($seats | Where-Object { $got -notcontains $_ })
}
$offP = LogLen; $missing = $seats
for ($try = 1; $try -le 3 -and $missing.Count -gt 0; $try++) {
  Press 'P' 0x50 0x19
  for ($w = 0; $w -lt 12 -and $missing.Count -gt 0; $w++) { Start-Sleep 1; $missing = AiMissing $offP }
  if ($missing.Count -gt 0) { Log "P try ${try}: no set_isAI true row yet for $($missing -join ', ')" }
}
if ($missing.Count -gt 0) { Fail "P never took: seats still human: $($missing -join ', ') (the match would freeze at the first council vote)" 3 }
Log "P confirmed: set_isAI true for $($seats -join ', ')"
Start-Sleep 2
Press 'Tab' 0x09 0x0F
Start-Sleep 1
Press 'F10' 0x79 0x44
$start = Get-Date
Log "running $Minutes min"
# the L macro's effect, read from the live game.log (testbed ai-log): the largest hegemony in the bthreat rows. The
# expected jump comes from the installed L macro (prefs.sav) (every `resAll Hegemony N` raises every faction by N, so the
# maximum rises by at least the resAll sum), not from a fixed total.
function LateGrant {
  # the macros the game runs are in prefs.sav (mod.py wrote them from the scenario, speed placeholder included); read them
  # with the mod's own save reader. PowerShell 5.1's ConvertFrom-Json cannot read scenario.json (keys 'M' and 'm' collide).
  # (the code goes in on stdin: 5.1 drops double quotes from native arguments)
  $py = @'
import sys, re
sys.path.insert(0, sys.argv[1])
import hxser
from pathlib import Path
p = hxser.load_save(Path(sys.argv[2]).read_text(encoding='utf-8'))
print(sum(float(m.group(1)) for c in p['shortcutCommands'][3] for m in [re.match(r'\s*resAll\s+Hegemony\s+(-?[0-9.]+)', c)] if m))
for c in p['shortcutCommands'][3]:
    print(c.strip())
'@
  # line 1 = the Hegemony grant sum, then the L macro's lines (one per output line) in $script:lateLines
  try {
    $out = @($py | & $python -I - $PSScriptRoot (Join-Path $GameDir 'prefs.sav') 2>&1 | ForEach-Object { "$_" })
    if ($LASTEXITCODE -ne 0) { throw "python exit ${LASTEXITCODE}: $($out -join ' ')" }
    $script:lateLines = @($out | Select-Object -Skip 1 | Where-Object { $_ -ne '' -and $_ -notmatch '^speed\s' })
    return [double]($out[0].Trim())
  } catch { Log "WARN: cannot read the L macro from prefs.sav: $_"; return 0.0 }
}
# the L macro's lines but `speed N` (the F10 press repeats those, so a `speed` row cannot say L ran)
$lateLines = @()
$lateGrant = LateGrant
if ($LateMin -gt 0) { Log "late boost expected: max hegemony +$lateGrant (resAll Hegemony sum of prefs.sav's L macro)" }
# The console lines a hotkey macro ran, read from the live log: testbed/ailog.json traces h2d.Console.runCommand, one
# `call` row (fn Console.runCommand, a1 = the line) after each line ran; a line that threw leaves no row. The macro's own
# `ai true` (P) calibrates it: without that row in the log the trace is not in this boot and L is judged as before.
function ConLines($off) {
  $rows = [regex]::Matches((LogText $off 3MB), 'fn : Console\.runCommand,(?:(?!AIMOD \{).)*?a1 : ([^\r\n]*?), t : [0-9.]+, g : [0-9.]+\}', 'Singleline')
  return @($rows | ForEach-Object { $_.Groups[1].Value.Trim() })
}
# the lines of $want (multiset) that $ran does not contain
function MissingLines($want, $ran) {
  $pool = New-Object 'System.Collections.Generic.List[string]'
  foreach ($r in $ran) { $pool.Add([string]$r) }
  $miss = @()
  foreach ($w in $want) { $i = $pool.IndexOf([string]$w); if ($i -ge 0) { $pool.RemoveAt($i) } else { $miss += $w } }
  return $miss
}
$conTrace = (@(ConLines $offP) -contains 'ai true')
Log ("console trace (Console.runCommand rows): " + $(if ($conTrace) { 'on' } else { 'not in this boot: L is judged by the hegemony grant only' }))
$lateSeen = $false; $lateOff = 0
# largest hegemony in bthreat rows with gLo < g <= gHi; -1 = none
function HegMax($gLo, $gHi) {
  $best = -1
  foreach ($m in [regex]::Matches((LogText $offO 3MB), 'e : bthreat, f : \w+, h : ([0-9.]+),.*?, g : ([0-9.]+)')) {
    $g = [double]$m.Groups[2].Value
    if ($g -gt $gLo -and $g -le $gHi) { $best = [Math]::Max($best, [double]$m.Groups[1].Value) }
  }
  return $best
}
# eliminations (rules/elim.py `elim` rows: f faction, v LossReason, g game second): a faction that loses its last base is
# out, the match goes on with the others (the result screen is skipped, so game time does not stop; a frozen game time is
# still a failure). Each row is logged once.
$elims = [ordered]@{}
function NewElims {
  foreach ($m in [regex]::Matches((LogText $offO 1MB), 'e : elim, f : (\w+), v : (\w+),[^\r\n]*?g : ([0-9.]+)\}')) {
    $f = $m.Groups[1].Value
    if (-not $elims.Contains($f)) {
      $elims[$f] = ('{0} g{1:n0}' -f $m.Groups[2].Value, [double]$m.Groups[3].Value)
      $left = @($seats | Where-Object { -not $elims.Contains($_) })
      Log ("ELIMINATED: $f ($($elims[$f])); still standing: $($left -join ', ') ($($left.Count)): the match goes on")
    }
  }
}
$lateDone = $false; $lateTries = 0; $lateG = -1; $lateAt = $null; $lateBase = 0; $lastSpeed = Get-Date
# a stalled match: game time in the AIMOD rows not advancing for $StallSec s while the game runs. The usual cause is a
# window that waits for the human (council vote, popup, end screen); the log's last Politics rows say which.
$StallSec = 75; $gLast = LastG $offO; $gAt = Get-Date
MemSample 0 $gLast; $memAt = Get-Date
# the match ends at the first win row (rules/winend.py: the first victory the game would have given, blocked by the testbed or
# not), as the real game would: tools/winrow.py reads it; -Minutes stays the upper bound (`end: time`)
$winPy = Join-Path $PSScriptRoot 'winrow.py'; $endLine = 'end: time'
$deadline = $start.AddMinutes($Minutes)
while ((Get-Date) -lt $deadline) {
  Start-Sleep 5
  $w = & $python -I $winPy $gameLog $offO 2>$null
  if ($LASTEXITCODE -ne 0) { Fail "winrow.py failed (exit $LASTEXITCODE)" 1 }
  if ($w) { $endLine = "$w".Trim(); break }
  NewElims
  if (((Get-Date) - $memAt).TotalSeconds -ge 60) { MemSample (((Get-Date) - $start).TotalMinutes) (LastG $offO); $memAt = Get-Date }
  $gNow = LastG $offO
  if ($gNow -gt $gLast) { $gLast = $gNow; $gAt = Get-Date }
  elseif (((Get-Date) - $gAt).TotalSeconds -ge $StallSec) {
    $gs = ([string]$gLast); $gs = $gs.Substring(0, [Math]::Min(7, $gs.Length))
    $voters = @([regex]::Matches((LogText $offO 400KB), "fn : Politics\.placeVotes, f : (\w+),[^\r\n]*?g : $([regex]::Escape($gs))[0-9]*\}") | ForEach-Object { $_.Groups[1].Value })
    $why = if ($voters.Count -gt 0) { "council vote at that time: placeVotes rows from $($voters -join ', '), none from $((@($seats | Where-Object { $voters -notcontains $_ })) -join ', ') (a seat waiting for a human vote/popup)" } else { 'no council rows at that game time (pause, popup or end screen: look at the game window)' }
    NewElims
    $after = if ($elims.Count -gt 0) { "; eliminated so far: $(($elims.GetEnumerator() | ForEach-Object { "$($_.Key) ($($_.Value))" }) -join ', ') (an elimination does not stop game time by itself: rules/elim.py skips the result screen, so a pause here is something else)" } else { '; no elimination row before it' }
    Fail ("game time frozen at g $gLast for {0:n0} s: $why$after" -f ((Get-Date) - $gAt).TotalSeconds) 4
  }
  $lateNow = ((Get-Date) - $start).TotalMinutes -ge $LateMin
  if ($LateGame -gt 0) { $lateNow = ((LastG $offO) -ge $LateGame) -or (((Get-Date) - $start).TotalMinutes -ge $LateMin * 2) }
  if ($LateMin -gt 0 -and -not $lateDone -and $lateNow) {
    $lateG = LastG $offO; $lateBase = [Math]::Max(0, (HegMax ($lateG - 300) $lateG)); $lateOff = LogLen; Press 'L' 0x4C 0x26; Start-Sleep 1; Press 'F10' 0x79 0x44; $lateTries++; $lateDone = $true; $lateAt = Get-Date
    Log ("L pressed at g {0:n0}, {1:n1} real min" -f $lateG, ((Get-Date) - $start).TotalMinutes)
  }
  # L confirmed by its lines (every scenario, whatever they hold; the hegemony judgement below only covers a resAll grant):
  # 12 s after a press every macro line but `speed` must have a Console.runCommand row. None ran: the press was lost
  # (window busy / key down+up inside one frame), press again, at most 3 presses. Some ran: a line threw; pressing again
  # would repeat the lines that ran (resAll twice), so only report it.
  if ($lateAt -and $conTrace -and -not $lateSeen -and $lateLines.Count -gt 0 -and ((Get-Date) - $lateAt).TotalSeconds -ge 12) {
    $miss = @(MissingLines $lateLines @(ConLines $lateOff))
    if ($miss.Count -eq 0) { Log "L confirmed: all $($lateLines.Count) macro lines ran: $($lateLines -join ' | ')"; $lateSeen = $true }
    elseif ($miss.Count -lt $lateLines.Count) { Log "WARN: L ran $($lateLines.Count - $miss.Count) of $($lateLines.Count) lines, no row for: $($miss -join ' | ') (a line threw? not pressing again)"; $lateSeen = $true }
    elseif ($lateTries -lt 3) { Log "L missing: no macro line ran within 12 s of the press (try $lateTries): pressing L again"; $lateOff = LogLen; Press 'L' 0x4C 0x26; Start-Sleep 1; Press 'F10' 0x79 0x44; $lateTries++; $lateAt = Get-Date }
    else { Log "WARN: L never ran after $lateTries presses (no Console.runCommand row of its lines)"; $lateSeen = $true }
  }
  # the press can miss (2026-10-24 17:30: nobody passed 14k, no leader all match): 90 s later (the rows are throttled and
  # 45 s saw none) the maximum hegemony in fresh threat rows must have risen by the scenario's resAll grant (90% of it)
  # over the maximum before the press, else press again, at most 3 presses. No grant in the L macro or no rows: no judgement.
  if ($lateAt -and $lateTries -lt 3 -and ((Get-Date) - $lateAt).TotalSeconds -ge 90) {
    $h = HegMax $lateG 1e12
    if ($lateGrant -le 0) { Log 'late boost: the scenario L macro has no resAll Hegemony grant, not judged'; $lateAt = $null }
    elseif ($h -lt 0) { Log 'late boost: no threat rows after the press, not retrying'; $lateAt = $null }
    elseif ($h - $lateBase -ge 0.9 * $lateGrant) { Log "late boost seen (max hegemony $lateBase -> $h, expected +$lateGrant)"; $lateAt = $null }
    elseif ($conTrace -and $lateSeen) { Log "late boost: the L lines ran (console rows) but max hegemony went $lateBase -> $h (expected +$lateGrant): not pressing again, a second grant would double it"; $lateAt = $null }
    else { Log "late boost missing (max hegemony $lateBase -> $h, expected +$lateGrant): pressing L again"; $lateG = LastG $offO; $lateBase = [Math]::Max(0, $h); Press 'L' 0x4C 0x26; Start-Sleep 1; Press 'F10' 0x79 0x44; $lateTries++; $lateAt = Get-Date }
  }
  # speed x4 again every minute (idempotent macro): match 33 (2026-10-25 02:18) stayed at x1 after the L press
  # (36 game min in 18 real, the match before 67)
  if (((Get-Date) - $lastSpeed).TotalSeconds -ge 60) { Press 'F10' 0x79 0x44; $lastSpeed = Get-Date }
  if (-not (Game)) { Log ("game gone after {0:n1} min (crash?)" -f ((Get-Date) - $start).TotalMinutes); exit 2 }
}
$p = Game
MemSample (((Get-Date) - $start).TotalMinutes) (LastG $offO)
Log $endLine
Log ("ran {0:n1} min, closing" -f ((Get-Date) - $start).TotalMinutes)
$p.CloseMainWindow() | Out-Null
if ($p.WaitForExit(30000)) { Log 'closed normally' } else { Stop-Process -Id $p.Id -Force; Log 'no exit in 30 s: killed' }
MemFlush  # newer than the log's last write, which `mod log` checks
