# Goal transport across pause and save/load (docs/TESTBED.md "Goal transport"). Runs beside tools\match.ps1, which
# launches, starts and closes the match: start `mod.cmd match 7 *> OUT` and this script with -MatchOut OUT together.
# Waits for match.ps1's "running" line in -MatchOut, then: goal set (rev a), Space (pause), goal set (rev b) while
# paused, Space (resume), console `save`, console `reload` (loads PREFS.lastSave), and reports gsess / gack rows after
# each step. -DryRun: only the game.log readers against the current game.log, no keys, no goal writes.
param([string]$MatchOut, [string]$Faction = 'Fremen', [int]$Target = 1304, [switch]$DryRun)
$ErrorActionPreference = 'Stop'
$root = Split-Path (Split-Path $PSScriptRoot)
$gameLog = Join-Path $root 'game.log'
$mod = Join-Path $root 'ai-mod\mod.cmd'
Add-Type @'
using System; using System.Runtime.InteropServices;
public class K2 {
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, UIntPtr extra);
  public static void Tap(byte vk, byte scan) {
    keybd_event(vk, scan, 0x8, UIntPtr.Zero); System.Threading.Thread.Sleep(60);
    keybd_event(vk, scan, 0x8 | 0x2, UIntPtr.Zero);
  }
}
'@
function Log($m) { Write-Output ("[{0}] {1}" -f (Get-Date -Format HH:mm:ss), $m) }
function Focus {
  $p = Get-Process D4X -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
  if (-not $p) { Log 'D4X not running'; exit 1 }
  [K2]::keybd_event(0x12, 0x38, 0, [UIntPtr]::Zero); [K2]::keybd_event(0x12, 0x38, 2, [UIntPtr]::Zero)
  [K2]::ShowWindow($p.MainWindowHandle, 9) | Out-Null; [K2]::SetForegroundWindow($p.MainWindowHandle) | Out-Null
  Start-Sleep -Milliseconds 400
}
function Press($name, $vk, $scan) { Focus; [K2]::Tap($vk, $scan); Log "pressed $name" }
$scan = @{ 's' = 0x1F; 'a' = 0x1E; 'v' = 0x2F; 'e' = 0x12; 'r' = 0x13; 'l' = 0x26; 'o' = 0x18; 'd' = 0x20 }
function Console($cmd) {
  Press '/' 0xBF 0x35; Start-Sleep -Milliseconds 500
  foreach ($c in $cmd.ToCharArray()) { [K2]::Tap([byte][char]$c.ToString().ToUpper(), [byte]$scan[$c.ToString()]); Start-Sleep -Milliseconds 80 }
  [K2]::Tap(0x0D, 0x1C); Log "console: $cmd"
}
# game.log readers: AIMOD rows only, from line $from on (1-based). The game holds the file open for writing:
# File.ReadLines asks for read sharing only and fails, so every read shares ReadWrite.
function ReadLog {
  $fs = [System.IO.FileStream]::new($gameLog, 'Open', 'Read', 'ReadWrite')
  $sr = [System.IO.StreamReader]::new($fs)
  try { while ($null -ne ($l = $sr.ReadLine())) { $l } } finally { $sr.Dispose() }
}
function Rows($kind, $from = 1) {
  $n = 0
  foreach ($l in (ReadLog)) {
    $n++
    if ($n -ge $from -and $l.StartsWith("AIMOD {e : $kind,")) { [pscustomobject]@{ n = $n; line = $l } }
  }
}
function Lines { ((ReadLog) | Measure-Object).Count }
function LastG { $g = -1; foreach ($l in (ReadLog)) { if ($l -match ', g : ([0-9.]+)\}$') { $g = [double]$Matches[1] } }; $g }
function Show($kind, $from) { foreach ($r in @(Rows $kind $from)) { Log ("  {0}: {1}" -f $r.n, $r.line.Substring(0, [Math]::Min(200, $r.line.Length))) } }

if ($DryRun) {
  $hold = [System.IO.FileStream]::new($gameLog, 'Open', 'Write', 'ReadWrite')  # as the running game holds it
  Log "lines $(Lines), last g $(LastG)"
  Show 'gsess' 1
  Log "gack rows: $(@(Rows 'gack' 1).Count)"
  $hold.Dispose()
  exit 0
}
while (-not (Select-String -Path $MatchOut -Pattern 'running ' -Quiet -ErrorAction SilentlyContinue)) { Start-Sleep 2 }
Log 'match running'; Start-Sleep 20
Show 'gsess' 1

$from = Lines; & $mod goal set $Faction $Target | Out-Null; Log "goal set $Faction $Target"
Start-Sleep 8; Show 'gack' $from

Press 'Space (pause)' 0x20 0x39; Start-Sleep 3
$g0 = LastG; $from = Lines
& $mod goal set $Faction $Target --priority high | Out-Null; Log "goal set $Faction $Target --priority high (while paused)"
Start-Sleep 20
Log "paused 20 s: game.log +$((Lines) - $from) lines, g $g0 -> $(LastG), gack rows $(@(Rows 'gack' $from).Count)"
Press 'Space (resume)' 0x20 0x39; Start-Sleep 10
Log "resumed: g $(LastG)"; Show 'gack' $from

$from = Lines; Console 'save'; Start-Sleep 8
Console 'reload'
# a loaded save logged "[Game] Loading done" and then no AI row for 150 s (02:36 run): it starts paused
function Has($pat, $from) { $n = 0; foreach ($l in (ReadLog)) { $n++; if ($n -ge $from -and $l.Contains($pat)) { return $true } }; $false }
$t = 0; while (-not (Has '[Game] Loading done' $from) -and $t -lt 120) { Start-Sleep 3; $t += 3 }
Log "loaded after $t s, g $(LastG)"; Start-Sleep 3
foreach ($try in 1, 2) {
  Press 'Space (resume after load)' 0x20 0x39; Start-Sleep 15
  Log "g $(LastG), gsess rows $(@(Rows 'gsess' $from).Count)"
  if (@(Rows 'gsess' $from).Count) { break }
}
Show 'gsess' $from
Start-Sleep 25; Show 'gack' $from
$from = Lines; & $mod goal clear $Faction | Out-Null; Log "goal clear $Faction"
Start-Sleep 10; Show 'gack' $from
Log 'driver done'
