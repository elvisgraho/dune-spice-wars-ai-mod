# Combat testbed

Starts a random-map match with 4 AI factions that already have armies, money and war declared, so combat starts within minutes.

## Use

```powershell
ai-mod\mod.cmd testbed on      # game closed; re-run after editing scenario.json, patches/data.json or anything in tools/ (boot files are built only here)
ai-mod\mod.cmd launch          # or start normally
```
1. Main menu: press **O** → the match starts loading (no lobby).
2. In game: press **P** once. You become AI too, speed x4. Diplomacy is left to the AIs (no forced war, so truces survive pressing P again after a Tab).
3. Press L to mark an incident, F9/F10 for speed 2/4, K to toggle fog, or `/` for the console.
   Tab/Shift+Tab takes control of a faction and can switch its AI off, as can a player Landsraad vote.
   Press P to restore the AIs. Check the report's AI-off windows before judging behavior.

### Unattended match (agents)

`ai-mod\mod.cmd match [minutes]` runs for up to 17 real minutes by default. It uses the speed and late macro schedule
saved by `testbed on`. Reinstall to apply edits to the scenario. The driver uses an existing game window in the selected
game directory or requests a Steam launch, waits up to 180 seconds for that window and gives a new launch 14 seconds
to reach the menu. It keeps the same process ID for input, sampling and shutdown. An explicit `-ProcId` must match a
window in `-GameDir`. At the end it requests a normal close and allows 30 seconds before forcing the process to exit.

- The driver posts O to the game window and waits up to 120 seconds for positive game time in new log rows.
  A timeout in posted mode triggers one retry with foreground input. `mod match N --fg` starts in foreground mode.
  If focus cannot be confirmed the driver exits before sending the key. After startup it confirms P before Tab and F10.
  The Python helpers use the mod's virtual environment when present.
- Driver checks: `match.ps1` waits for game time `g > 0` in `game.log` before P, then confirms it: every seat of the `Player.__constructor__` rows needs a `Faction.set_isAI ... a1 : true` row with another src (`<none>`); up to 3 presses, then `FAIL` and exit 3. The late boost is judged by the delta of the maximum `bthreat` hegemony over the maximum before the L press (>= 90% of the scenario's `resAll Hegemony` sum, read from the installed `prefs.sav` L macro through `hxser`; `mod.py` runs the driver with Windows PowerShell 5.1, whose `ConvertFrom-Json` cannot read `scenario.json`, keys `M`/`m` collide). Game time `g` not advancing for 75 s ends the match (exit 4) with the last council `placeVotes` rows saying which seat did not vote. Exit 3 = never started / P never took, 4 = frozen, 2 = crash. An elimination (`elim` row below) does not end or stop the match: the driver logs `ELIMINATED: <faction> (<reason> g<g>); still standing: ...` once per faction and goes on; a frozen game time after one still exits 4, and its message lists the eliminations seen (an elimination is no pause by itself).
- Match end: the runner polls `game.log` every 5 s (`tools/winrow.py`) and ends the match, the same clean close as at the time cap, at the first `win` row (below): the first victory the game would have given, though the testbed blocks Hegemony / Political / Economy, or one that really fired (`allowVictories`, last-standing Supremacy). It prints `end: win <victory> <faction> g<g> blk<0|1>` (blk 1 = blocked, a milestone; tools/matchoutcome.py classifies); with no row `end: time` (`mod match N`: N is only the upper bound). Test: `tools/test_winrow.py`.
- Old path: `keybd_event` with scan codes after an Alt tap + `SetForegroundWindow` on the game window, per key. Computer-use tools don't work for this: each screenshot / key call left the desktop in front and minimized the fullscreen game, so keys landed nowhere. No screen capture is needed; `mod log` (HEALTH, game time, AI OFF windows) is the check.

`ai-mod\mod.cmd testbed off` restores vanilla (boot files from `backup/`, pack removed, prefs macros restored). The prefs snapshot (`work/state.json` `prefs`) is taken once, before the first `testbed on` changes `prefs.sav`, saved to disk before `prefs.sav` is written, and never re-taken while it exists. It never keeps testbed macros: a slot whose commands are all ones a scenario macro emits (`mod.clean_macros`) is stored and restored empty (the game default). If a snapshot was lost and `prefs.sav` still holds testbed macros, `on` warns and snapshots those slots empty; `testbed status` warns when the recorded snapshot holds testbed macros, and `testbed off` then restores those slots empty and warns; re-enter your own macros in the game.

## What `testbed on` changes

| Change | How |
|---|---|
| AI decision logging (`ai-log`) and behavior rules wired by `tools/behave.py` | appended functions and redirected calls in both boot files; behavior catalog in AI-POLICY |
| Dev console + admin hotkeys always on | 1 byte in `Main.initPrefs`, both boot files (`admin-always-on`) |
| Skirmish factions limited to `factions` | data: `gameMode.Default.props.playableFactions` (also limits the normal Skirmish lobby) |
| Map `AllFactions` resized to `mapCells` (vanilla 200; 130 ≈ Medium, for faster contact) | data: `mapType.AllFactions.props.numCells` |
| Each main base spawns `armies[faction]` at start | data: `structure.<base>.startUnits` (after the ornithopter) |
| Big starting stockpiles | data: `faction.startResources` (non-mode entries); applies to all modes while installed |
| Your `patches/data.json` AI changes | same pack, so you test your mod |
| O/P/K/L/F9/F10 macros and scenario fog setting | `prefs.sav` (`shortcutCommands`, `admin.noFog`) |

`noFog` is game-wide: `Faction.applyVisibility` marks every cell visible for every faction, AI included. The testbed runs with fog on (`noFog: false`, our AI respects fog); pressing K blinds-off every AI too. Factions start with 1000 Intel and 10 agents (`startResources` Intel / Agent) for operation tests.

The map seed is whatever `PREFS.seed` holds: random only while it is 0. A scenario's `seed N` macro line stores N in `prefs.sav` for good (`testbed off` restores the macros, fog and seed from the snapshot); `altar` / `lardah` set 5705907, so archives since 2026-10-27 were played on that one map unless a scenario sets another. Put `seed N` in the O macro of any scenario whose map matters; `seed 0` hands the choice back (see Benchmark). AI difficulty is **Insane** (hard-coded in `allFactionsNewGame`). Hegemony, political and economy victories are blocked (scenario key `allowVictories` unblocks Hegemony / Political / Economy), so matches run until military supremacy.

## Scenario knobs (`testbed/scenario.json`)

`factions` (2–7, from Atreides/Harkonnen/Smugglers/Fremen/Corrino/Ecaz/Vernius; DLC factions need the DLC), `humanSlot` (index in data order of the faction you start as), `mapCells`, `noFog`, `startResources`, `armies` (unit ids must belong to that faction; see `unit` sheet), `constants` (`{"AI_X": 5}` or a per-difficulty list), `macros` (key → console lines; `{WAR_ALL}` expands to War between all `factions`, `{humanSlot}` to the index).

Fast-testing keys (absent = unchanged behavior, a bad value stops `testbed on`):
- `speed` (number 1-20, default 4): every macro command that is exactly `speed 4` (P, F10, L) becomes `speed <v>`; `speed 2` (F9) stays. `lateMinutes` stays "real minutes at x4": `mod match` converts it to the same game minute (`lateMinutes * 60 * 3.75` game s, read from the live log, real time `lateMinutes * 4 / speed` x2 as the cap). `mod match N` stays N real minutes, so at speed 8 give half for the same game time; it prints the expected game minutes. Above x5 the engine's frame clamp tightens (1/30 s), so a slow frame loses game time: measure game s per real s from `t`/`g` rather than trusting the nominal speed.
- `aiDifficulty` (`Easy` / `Normal` / `Hard` / `Insane`, default `Insane`): `allFactionsNewGame` hard-codes Insane (difficulty 3) for every AI seat; a lower level patches that one constant (boot patch `ai-difficulty-<level>`, boot.py `_ai_difficulty`), so the AI seats get that level's start bonus (`faction.startResourcesByDifficulty`: Hard +500 Solari +200 Plascrete, Insane +1000 / +400, none below) and its per-difficulty `AI_*` constants (216 of 1311 constants differ by level). The slot faction still reads Medium after `ai true`.
- `allowVictories` (list of `Hegemony` / `Political` / `Economy`, default none): the named victories stay available in that scenario's build (see `govlead`, `closerace` below); a bad name stops `testbed on`. Any subset works in any order: each named slot of the blocked array reads another `EndReason` constructor that is none of the three victories (boot.py `_blocked_victory_slot`, resolved by name through the enum's static init).

`mod.cmd testbed on <name>` (or `--scenario <name>`) overlays `testbed/scenarios/<name>.json` on the base scenario.
Top-level keys replace; later builds and `match` keep the selected variant until the next `testbed on`.
`factionResources` overrides shared starting resources for named factions.
`dataMods` (list, testbed only) stands in for another mod's rows, to run the AI on content it has never seen. It runs first, so
the added ids can appear in `factions`. `{"op": "clone", "sheet", "from", "id", "set": {"texts.name": ...}}` appends a copy of
one row under a new id (`set` takes dotted paths, list indexes as numbers). `{"op": "cloneFaction", "from": "Corrino", "id":
"ModCorrino"}` appends a playable faction: the faction row, its main-base region (`<id>Base`) and structure, and the units
that structure starts with (`<id>_<unit>`). Rows are only appended; the pack is the usual `testbed.pak`, and the rules read the
added rows through `work/data.effective.cdb`. Whether the game seats a cloned faction on the map is unverified: if the match
will not start, that is the finding.

| Variant | Use |
|---|---|
| `altar` | Altar capture-ownership reproduction, based on `raze` with map seed 5705907. Use `mod match 14`; verify claims against minor-raid defense. Combat timing can differ |
| `modded` | Unknown-content check: `ModCorrino` (Corrino clone, new faction kind) plays as a fifth faction, plus a new Atreides unit `A_TrooperMod` and a new mission `MModSupplyDrop`. Policy: an unknown faction keeps our generic AI. Use `mod testbed on --scenario modded`, then `mod match 12`; expect no `trap` / `rfail` rows and orders and builds by `ModCorrino` |
| `normal` | Realistic game: the game's own start resources and start units, every AI seat on Normal (`aiDifficulty`), all three victories enabled, no grants / wars / L / switches, speed 8. Ends at the first real victory |
| `killplan` | `fast` (raze at speed 8) with the config `"switches": {"KILL_DAYS_DIV": 200}` (a number >= 1; test lever, default 1 leaves the build byte-identical): rules/victory.py divides `VP_FULL_D` and `VP_ASM_D` by it, so a whole base reads `kr` 2.65 / `kd` 3.3 days fresh and a fresh level-2 intervene starts in a fast match. The L macro grants the leader `res Hegemony` 4000: the testbed blocks victories, the leader climbs about 160 Hegemony a day from 20200 and its `elr` falls from about 71 (g860) to 0 at about g2330, so a bigger grant ends every plan at disrupt early. Expect: `vplan` lvl 2 / intervene from about g860, `kr` 2.65 fresh then 2.6 x life ratio in run mode, `kd` 3.3 then 2.1 (1.6 at 76%), lvl 2 kept through a lost wave and the re-arm until `elr` < 2 (about g2210-2330), only then lvl 1 `rej kill`; no scenario number moves the leader finish, so no intervene passes after about g2330. Use `mod testbed on --scenario killplan`, `mod match 20`; read `vplan` with `lvl` 2 / `why` intervene and its `kr` / `kd`, then `bcamp` `phase` (0 > 1 > 2), `kstrike` `why` (bar / plateau / timeout), `kitend`, and `bcp` `life`. A faction still at `rej kill` has a leader finish under `kd` Read `elr` 0 / `el` 1 for the rest of a killplan match as the real model, not a bug: match 20261217-090152 had Fremen past 30000 from g4480 (`vheg` `h` 30393, `fin` 0; Atreides 30200 for g4110-4360) with `vplan` el 1 / elr 0, and the game went on only because the testbed blocks the Hegemony victory (30000 is the engine's const 8, read as the real threshold). The el track before that matches `vheg` `fin` (el = fin + 1). Eliminations do not stop it: a base kill (Atreides, g2315 in match 20261217-211827) used to end the match as frozen because the loser's result screen paused game time; rules/elim.py skips it and logs `elim` rows, so the survivors play on to the 30k Hegemony `win` row. The match 20261217-211827 slot was Harkonnen (`humanSlot` 1 of Atreides, Harkonnen, Smugglers, Fremen), not the eliminated faction. |
| `late` | Late-game leader containment; L boost after `lateMinutes` real minutes, normally 6 |
| `lardah` | Lardah capture and worm recovery on map seed 5705907, with `campaignTarget` pinning Harkonnen's foothold capture to Lardah. Use `mod check-lardah` |
| `raze` | Short campaign test; boost after 1 real minute, larger armies and forced wars against the boosted leader. Use `mod match 20` to cover multiple attack windows; not an economy/expansion test |
| `wormtest` | Lardah's setup plus `wormTest`: sandworms spawned beside AI armies on purpose. Use `mod check-worm` (see below) |
| `choamlead` | `fast` with `factionResources` Smugglers `CHOAMShare` 420 (42% of 1000: the CHOAM leader gate of rules/bkill.py is met when the market opens, g 900) and Solari 3000, the L macro without its `resAll` / `res` Hegemony grant, and `allowVictories` Economy (CHOAM is the one live route; heg and Governor read off). Use `mod testbed on --scenario choamlead`, `mod match 20`. Never run live yet. Expected after g 900: Smugglers `vplan` `plan lead` `rl choam` `sr choam`; `bthreat` Smugglers `rt choam` `c%` 0.42; the others' `vplan` `lead` Smugglers `why disrupt` `lim money` (a war on Smugglers); Smugglers `chbuy` `m route` (target 45) then `m bid` once its `choam` `eta` <= 6; `dlead` rows only if some AI offers Solari to Smugglers; 0 `cnobj` / `cnact` rows (Governor route off: use `govlead`), except `cnobj` `dilute` rows from AIs under 25% own shares if a CHOAMDilution resolution reaches a council agenda (random, cooldown 2 councils: `resolution` / `placeVotes` rows with CHOAMDilution, yes votes from the `dilute` seats; a pass takes 20% of every player's shares). With 3000 Solari Smugglers need 81 more shares at +150..200 a day, so the win comes tens of game days after g 900. A buy past 50% (strictly more) ENDS the match (`ChoamMarket.checkVictory`, no hold time): the last `choam` rows show Smugglers over 0.5 and `mod match` reports `game time frozen at g ...` (exit 4), not a clean `ran N min`. A dilution pass or a sale can pull it back first; vanilla's `checkCHOAMShares` sells one share when Solari reads poor, so a 3000 start may bleed shares: read `choam` `why sell` |
| `choamlead-cd` | `choamlead` (Economy allowed, so a buy past 50% ends the match) with Smugglers on fast's 25000 Solari and a 400 share start (40%: above CHOAM_MIN 0.38, and 101 shares to cross against a pool of 100, so the win waits for the first share generation / Minor Houses refill instead of coming ~2 game days after g 900; a 420 start with 25000 Solari would win in ~8 s real): the limit is `cd` / `pool`, not money. The CHOAMDilution vote rows as in `choamlead` (`dilute` from AIs under 25%); a win ends the match like `choamlead` (exit 4 `game time frozen`). Expected: the others' `vplan` `why deny` `lvl 0` `gap` `cd` or `pool` (no war), Smugglers `chbuy` `m route` / `bid` at full speed |
| `govlead` | `choamlead`'s base (no Hegemony grant, no CHOAM share edit) with `allowVictories` Political, `resourceCaps` Influence 1200, `factionResources` Harkonnen Standing 450 and the L macro line `charter CouncilSpeaker Harkonnen` (another charter owned first; a rival winning CouncilSpeaker removes it, then `inel`; LossOfRights revokes every active charter at its council's start (data `Charters_LoseAllActive`), so after a lost tenure Harkonnen stays `inel` to the end and the scenario cannot re-grant: one L press, no later macro, 012646: el 0 from g1203; read the late Governor rules from `govhold`). Use `mod testbed on --scenario govlead`, `mod match 20`. Expected: Harkonnen `cnest` `el` 1 from the L macro (g ~300), `vplan` `sr` `gov` `lim` `charter`. After the leaderless-pursue and Governor-candidate late rules: `cnobj` `pursue` with `cnact` invest rows, `vplan` `rl` Harkonnen, the others `deny`; a rival winning CouncilSpeaker removes the prerequisite (`inel`). The Governor tenure is 900 game s after the election (first council g 600): a Political win can end the match. Council with two Governor candidates (`cnr` DuneGovernor `nc` 2, no `no` choice): the deny factions' `cnact` `act vote` `r DuneGovernor` row backs the candidate that is not the leader; none = defect |
| `govopen` | `govlead` with Atreides / Smugglers / Fremen starting at Influence 0 (cap 1200, Harkonnen keeps 1200): the Governor route is not hopeless at the first council (`councilobj._drop_hopeless`), so the invest clicks, a DuneGovernor ballot and the others' deny can be seen (govlead `065454` never had one: equal caps, route dropped from g241). `mod match 25`. |
| `govhold` | `govlead` plus the L macro line `charter DuneGovernor Harkonnen`: Harkonnen governs from g ~300. Expected `cnest` `hold`, `cnobj` `hold`, the others `deny` and LossOfRights votes; the tenure ends the match with a Political win ~15 game min later (`mod match 20`). |
| `closerace` | A close Hegemony race with no leader and a spice tax due. `fast`'s setup with two factions (Atreides, Harkonnen), `allowVictories` Hegemony (route mask `en` 1: CHOAM and Governor read off), L macro after `lateMinutes` 6 (game s 1350 at speed 8, pressed at the first 15 s poll after it, so between g 1350 and ~1470, before the first tax at g 1530): `resAll Hegemony 17000` + `res Hegemony 600` (the faction in view, follows Tab: read the recipient from `bthreat`). The grants ADD to the natural score, whose measured spread and the tuning reasoning are in the scenario's `_doc`; expected finish g 2200-2800, after the second tax (g 2280) or a capture near it. No forced wars. Use `mod testbed on --scenario closerace`, `mod match 12`. Live check below ("Close race, no leader"). A Hegemony win ends the match (exit 4 `game time frozen`, as a Political win) |
| `opzone` | `fast` (speed 8) plus `opTest`: a Toxic Vapors zone trait forced onto zones holding AI armies. Use `mod check-opzone` (see "Operation zone row") |
| `roleplay` | `fast` plus the `roleplay` key (rules/roleplay.py): Atreides may not declare war on Fremen all match, Fremen not on Atreides until game second 2400. Use `mod match 13`, then `mod log --score` (see "Roleplay ban live check") |
| `diplocase` | Step 3 exit check: `fast` plus `resourceCaps` Influence 1200 (the start stock arrives instead of the 200 base cap) and `factionResources` Fremen Influence 0 (one faction cannot pay the 150-Influence pact while the others can). Use `mod testbed on --scenario diplocase`, `mod match 13`, then `mod log --score` (see "Step 3 diplomacy cases"). Never run live yet |
| `pivot4` / `pivot4-b` | Pivotal fourth-player Governor council scenario, a starting situation with no forced action: `govlead`'s Political-only Governor setup with `factionResources` Influence Harkonnen 700 (the candidate, Standing 450), Atreides 450, Smugglers 400, Fremen 0 (no seat), Atreides and Fremen at war with Harkonnen, the wars and the `charter CouncilSpeaker Harkonnen` grant in the P macro (g ~30, after `ai true`; no L press, `lateMinutes` 0). Atreides alone cannot match Harkonnen; Atreides + Smugglers can, so Smugglers decides. `pivot4`: Smugglers also at war with Harkonnen; `pivot4-b`: Smugglers at war with Atreides instead (the one line that differs). Read `cnact` act vote rows (`ch`, `sk`, `sd`, `pl`, `fl`), `cnf` / `cnv` / `cnr`, `pdec`, `vplan`. Use `mod testbed on --scenario pivot4`, `mod match 9` (a Governor win = election at a council g 600 / 1200 / 1800 + 900 game s tenure, so g 1500-2700; 9 minutes at speed 8 reach g ~3800). Self-check: `python tools/pilotcheck.py <archive>` row `scenario charter grant CouncilSpeaker Harkonnen` OK (Harkonnen `cnest` `el` 1 up to g 700), MISMATCH = the grant did not take. First run (2026-12-17, charter in L): MISMATCH, `el` 0 / `inel` in every row, Standing 450 without the +20 / +2000 Solari first-election effects, so the console grant never applied there; not run with the P macro yet |
| `choamcouncil` / `choamcouncil-nomil` | Concurrent council (g 1200, 1800), CHOAM market opening (g 900), and hegemony deadline scenario, nothing forced. `fast` with Solari 6000 start, `resourceCaps` Influence 1200, Smugglers CHOAMShare 300, `allowVictories` Hegemony + Economy and L `resAll Hegemony 15000` (pressed g 1350 = `lateMinutes` 6, landed g 1378; spice tax paid g ~1500, +1000 each, the next about g 2220); `-nomil` is the repeat with the deadline removed (no grant, Economy only) and the same L press time for its Atreides wars. Use `mod testbed on --scenario choamcouncil`, `mod match 9` (g ~3800: councils g 1800 / 2400 / 3000, second tax); read `chbuy` / `chtx` / `choam` `dk` `dsol`, `econ` sol, `cnact`, `vplan`. Calibrated from the 2026-12-17 archive (natural scores at g 1350 Atreides 9700, Fremen 8791, Harkonnen 6600, Smugglers 5558): `resAll Hegemony 19000` left the leader 1.3k from 30000, the tax (+1000) and one Annex (+1158) won at g 1566 before the g 1800 council; 15000 leaves it ~4.1k short after the g 1500 tax (arithmetic in the scenario `_doc`). If the leader's `vheg` `h` is above 28000 before g 1800 lower the grant. Not run live with 15000 yet |

`govlead` is the Governor scenario. The testbed blocks Hegemony, Political and Economy (`allFactionsNewGame` builds `gameplay.blockedVictories` in code, closure of `BaseConsole.initDebug`); `cnest` reads `lim off` while Political is blocked, so `cnfin` is never set. The scenario key `"allowVictories": ["Political"]` (names from Hegemony, Political, Economy) adds boot patch `allow-victory-<name>` (tools/boot.py): the slot of that victory in the blocked array reads a non-victory `EndReason` global, so `Game.isVictoryAvailable` is true for it and the array keeps its length. With only Political enabled `rules/bkill.py` reads the heg and CHOAM routes as off. A win ends the match: match.ps1 has no end-screen handling, so it should stop with exit 4 (`game time frozen`, 75 s after the last `g`) if `g` stops, and close the game; the log stays (unverified, never run).

Starting Hegemony resources are ignored by the game, so L grants the boost through `resAll` and `res`.
`res` targets the faction currently in view (`game.me`), which follows Tab; do not assume a fixed leader.
Check `bthreat` to confirm the recipient. `charter DuneGovernor <faction>` can set up a Governor test.

After the boost, the macro and match script restore x4. If the L press misses, the script checks `bthreat` after
90 seconds and retries, at most three presses, until a faction reaches 25k Hegemony.
L is also confirmed by its lines, whatever they hold (built, unrun): `testbed/ailog.json` traces `h2d.Console.runCommand` (rows `call` fn `Console.runCommand`, `a1` = the line, one per macro line, written after the line ran; an exception leaves no row). The driver reads `ai true` from them after P (trace on / off in its output), then 12 s after the L press needs a row for every L line but `speed N`: none ran = press again (max 3), some ran = `WARN`, no second press (the lines that ran would repeat). `tools/pilotcheck.py` row `scenario L macro lines` reads the same rows (a row proves the line ran, not that it had an effect: that is `scenario charter grant` / the hegemony judgement). The driver's own lines are kept in the archive's `launch.match.driver_log` (before 2026-12-18 nothing recorded whether L was pressed: the pivot4 2026-12-17 archive cannot say; wars are the default state, so `relationship ... War` lines leave no `dstat` row and prove nothing).
Both boot files are patched; which renderer the launcher selects remains unverified.

### Roleplay policy (`roleplay`)

`"roleplay": {"Atreides": [{"kind": "forbidDeclaration", "faction": "Fremen"}], "Fremen": [{"kind": "forbidDeclaration", "faction": "Atreides", "untilGameS": 2400}]}`
bans a faction's voluntary declarations of war on the named faction (`untilGameS`: absolute game seconds, omitted = the
whole match; rules/roleplay.py). Defense stays allowed. It reaches the boot build like `campaignTarget` (`patch_boots`
records it as `roleplay`, so switching scenarios re-patches); without the key `aimod_rpban` is always false and a match
is unchanged. `testbed on` refuses the whole policy (`ERROR: scenario roleplay: ...`) for an unknown faction or one not
in the match, a self-ban, a duplicate pair, an unsupported `kind` or extra key, a bad `untilGameS`, more than 4 rules
for a faction, an actor in `VANILLA_FACTIONS`, or the human-slot actor without an `ai true` macro. Rows: `rpon`, `rpblk`
(docs/LOG-CONTRACT.md).

### Campaign target pin (`campaignTarget`)

A natural campaign picks its foothold village by distance rules, so a check that needs a fight at one named village
can go a whole match without it (`check-lardah` 2026-12-16: Harkonnen chose Arrakeen). A scenario key
`"campaignTarget": {"Harkonnen": "Lardah"}` pins that faction's foothold capture (rules/bkcamp/muster.py) to the
village with that `placeName`. `lardah.json` sets it. The key reaches the boot build like `wormTest` (`patch_boots`
records it, so switching scenarios re-patches). Without the key, both boots stay byte-identical to a build without it.

- The pin holds while the village exists and is not the faction's own. It then skips the distance gates (FF_MIN,
  the foothold / stepping-stone range) and the exits for a partner foothold or a staging structure near the base.
- The other eligibility checks still apply: neutral or the leader's, not deep desert, not besieged or occupied by
  another faction, affordable Annex, not claimed by another member, and the muster power versus the defenders. A
  village that fails one of them, or is gone, leaves the normal choice for that pass.
- The log row `bcamp` with `act: pin` (`f`, `tgt`) appears once per faction and match, when the capture picked the pin.
  No row means the pin never applied (missing village or never eligible).
- The log row `bcamp` with `act: pinx` says why a live pin lost a pass (diagnostic only, once per 30 s per faction,
  only while the pin exists and the pick ended with no village or another one). `why` is `auth` (Authority below
  FF_AUTH 150; `au`), `cost` (Annex cost above Authority; `au`, `cost`), `claim` (another member's claim),
  `power` (muster power `P` below the `need`, BC_FF_K x defenders), or `other` (owner, deep desert, siege, occupier,
  Devastated). `tgt` is the village picked instead, null if none. There is no `dist` reason: the pin skips the
  distance gates.
- The row `bcamp` `act: footx` (no pin needed; once per 30 s per faction) says why the foothold pick ended with no village:
  `why` 1 a partner's foothold is backed, 3 our staging is already within BC_FOOT_NEAR, 4 no candidate passed, 5 the power
  test refused the rest (the test runs per candidate: a village our free power can't hold is the next candidate's turn);
  `nc` candidates that reached the Annex cost test, `ncost` those whose cost exceeded Authority, `nclaim`
  those another member claimed, `np` those the power test refused, `pb` the largest free muster power among them and `pn` the
  lowest bar (BC_FF_K x (at-war armies near the village + BC_FF_MIL)) among them, 0 with no refusal (`pb` under `pn`: too few
  free armies for any candidate; `pb` over it: the strong ones stood beside enemy armies), `au` our Authority. `eta` the leader's REAL_ETA in days as the denial reading tests it (under DEN_MIN_D: `den` 0). The unpinned pick has no flat FF_AUTH floor (killplan 120610: Authority
  was under 150 for 64-76% of Fremen's / Smugglers' samples): only each village's own Annex cost against the stock.
- `footcap` `tp`: the pick is a third party's village (owner at war with us, neither neutral nor the leader; BC_THIRD_KEY ranks it after every neutral / leader candidate). Check live: `footx` why 4 `nc` 0 followed by `footcap` `tp` true with a `footann`, not while a neutral / leader candidate stood; the owner's `vheg` / village count falls by it.
- `footcap` `rch`: the picked capture puts the base inside the march's reach (`_foot_reach`, shared.py: the `_arrive_gate(full=True)` terms for the largest max supply of ours, SUP_U, BC_ARR_RING, BC_DEP_SUP, asked of the village as our land). The pick ranks every candidate with `rch` true ahead of the rest (BC_REACH_KEY), else keeps its order. Failure: `rch` false for long while a nearer-in-reach village is in `acand` / the candidate list; or `pmx` `gfar` = `po` after a `footann` whose `rch` was true.
- The row `bcamp` `act: mskip` (once per 30 s per faction, only when the claim loop's village gate refused armies: `gl` on life, `gs` on the walk's supply, `sp` the lowest supply among those refused, `n` sent this pass, `tgt` the village) says why a pack that formed (`footgo`) has `footsg` `n` 0. The row `bcamp` `act: footsg` (with every `footcap`, once per 30 s per faction while a capture is picked) reads the capture's siege as
  the engine holds it: `vl` the village's life (percent), `oc` occupied, `bs` the besieging faction (`-` none), `n` our armies within
  BC_DR_AT of it, `ni` of them with no action, `nf` fighting, `dd` the village is dead, `nt` neutralised (life 0, no
  militia), `us` under siege, `ba` attackable by us. A pack that stands at the village with `ni` = `n`, `nf` 0 and `bs` `-` for
  minutes is a siege that never starts (killplan 161849: Smugglers at Za-iel g1090-1455, ArmySiege re-sent every pass, no fight);
  `vl` 100 with `nf` > 0 and `oc` false is a fight not breaking the village (militia).
- The log row `bcamp` with `act: pmx` (diagnostic only, once per 60 s per faction, every campaign pass) gives the power of P that Pm leaves out, by reason: `busy` (not free and not claimed: an order of its owner's controller, or free's own life / supply floors), `gate` (the arrival projection fails even at max supply: the same armies as `gfar`; an army only short of supply now is reachable: it counts in Pm and shows as `sh`), `life` (below BC_DEP_LIFE), `nostg` (beyond BC_MUSTER_R of the base and the member has no staging structure); `pm` and `p` for reference (`busy + gate + life + nostg` = `p` - `pm` for the pass, `sh` already inside `pm`; from the go on the gates are off, so only `nostg` stays). Every army is judged against its OWNER's controller orders, so the reporters of one coalition read the same `pm` for the same moment (killplan 20261217-090152: Atreides / Harkonnen Pm 609k beside Smugglers 302k at g3095 came from the reporter's own orders being read for an ally's armies).
- The `busy` of `pmx` splits into `br` (Resupply order) / `bh` (heal trip: our P_HEAL claim) / `bm` (Military order: vanilla siege or annex) / `bo` (other); `br + bh + bm + bo` = `busy`. Row `mflux` (docs/LOG-CONTRACT.md) lists the own armies that changed state between two passes of a member, from / to code, at most 12 per row. Live read that decides whether Resupply / heal-trip armies belong in Pm like the supply-short ones: in a muster, for the armies of an `mflux` row with `to` 7 / 8, find their next `mflux` row: if they go back to 1 / 2 / 3 within ~120 s and sit at the staging then (`muster` `n` rises), they return on their own and Pm may count them (then count `br` / `bh` armies whose life >= BC_DEP_LIFE and which pass the max-supply arrival projection); if they stay 7 / 8 for minutes, or come back to a place 400+ from the base (`d` of the later `skip` rows), counting them would start goes with a ring of 0 (killplan 20261217-202515 / 013103) and the Resupply must instead be waited out by the muster.
- `startResources` above a resource's storage cap never arrives: the game clamps the start stock to
  `resource.stats[0].baseStock` (Authority 500, Influence 200, Manpower 300, Plascrete 5000; lardah `snap` g 0 showed
  Authority 500 for 1500; that log, 20261216-080013, predates the cap: the cap landed in 20c903f at 10:20 and no lardah match has run since). Authority and Influence take the same code path (`DataCache.getMaxResStock` -> `stats[0].baseStock`, via `Faction` -> main base `Structure` -> `Object.getMaxResStock`), and govlead's Influence 1200 shows live (20261217-094555), so Authority needs no other fix. A scenario key `"resourceCaps": {"Authority": 1500}` raises that cap (data patch, all
  factions, whole match). Only `lardah.json` sets it. The other scenarios' Authority / Influence / Manpower /
  Plascrete starts are still clamped.
- `"switches": {"VANILLA_FACTIONS": ["Atreides"]}` (config, not a behavior switch: a list of faction kinds; there are no
  behavior switches, a change is the behavior itself; `testbed on` puts the map in AIMOD_SWITCHES, which thresholds.py
  applies at import; an unknown name stops `testbed on`; a different value re-patches and the archived boot record names it) runs
  the listed factions on vanilla AI in a match with ours. Layer A: the tick
  chain (hunt, raid, strat, base-kill, operations, ...) returns at once for them. `vanilla_gate` (rules/vgate.py) is
  the one helper a wrapper calls to pass a listed faction through to vanilla; the empty list emits nothing, so the
  default build is byte-identical (check `tools/bhash.py`). Crash / null fixes and the `ai-log` rows stay on for every
  faction, so a vanilla faction still writes `snap`, `order`, `end`, `fight`. An unknown kind, a duplicate or a
  non-list stops `testbed on`. The data pack (16 data edits) stays global: a listed faction is vanilla code on our data pack. `vsvanilla.json` is fast.json
  with Atreides listed (not the humanSlot faction, whose slot reads Medium after `ai true`); change the one name to
  rotate the arm. It is not yet a pure vanilla baseline (layer D and the data pack remain). `vanilla4.json` lists all four factions: the
  memory baseline (compare `mod log`'s `memory:` line with a fast-based match of the same length).
  `"switches": {"LOG_OFF": true}` (true / false only; test lever, false leaves the build byte-identical) makes `aimod_log` return at once: no AIMOD row is built or written (the game's own log stays, the hooks run on). `vanilla4quiet.json` = vanilla4 with it: the memory experiment's log-off arm. The match then has no `g` / `t` rows, so run it by real minutes (`mod match 21`) and read ws growth per real minute from the `memory:` samples (vanilla4: +237 MB per real minute, 2.1 -> 6.9 GB in 20.1 min).
- `"grantDevelopments": {"Fremen": ["SupportStructures"]}` lays a development's attributes on that faction's own
  trait from the first second (hidden; the development itself stays unresearched, so researching it later stacks).
  Unknown faction or development ids stop the build. For testing the base-kill kit without waiting for research;
  whether the game applies the copied attributes is unverified until a raze match shows Trooper damage 5 -> 7.5.
- This is a testbed lever, not AI behavior. The base raze target (the leader's main base) is not pinned.

### Worm-test episodes (`wormTest`)

Natural matches rarely put a sandworm on an AI army in the order phase a worm check needs. A scenario key
`"wormTest": {"every": s, "max": n, "orders": ["Regroup", "Engage", "Resupply"]}` builds `aimod_wormtest`
(`tools/rules/wormtest.py`). The key reaches the boot build (`patch_boots` records it, so switching scenarios
re-patches). Without the key, both boots stay byte-identical to a build without the rule.

At most once per `every` game seconds and `max` times per match, the rule picks an AI army whose live order is the
next kind: Military in Regroup, Military in Engage, or Resupply walking (phase Regroup). For the first 40 game seconds
(WTEST_GRACE) past `every`, only the kind whose turn it is counts; after that the next kinds are tried as well.
Without this, whichever kind first had an army on sand won.
The `wormtest` scenario allows 36 episodes. The army must pass the
engine's `canBeWormTarget`, must not be marked by a worm yet, and must have no worm within `WORM_NEAR`. The rule
spawns a non-instant worm (`State.spawnDebugWorm`) 45 away on worm-strikable sand and logs `wtest`
{f, a, oid, ot, ph, x, y, k}.

`mod check-worm` runs `testbed on wormtest`, a 10-minute match and the strict log checks. It then prints
the episodes; `mod log FILE --worm-episodes` prints them for an existing log. Each row shows the army's first
`wflee`/`wlet` within 25 s (and `weaten`), its order's fate within 60 s (kept, phase change, or end with its reason),
the phases of `worm.build_worm_release` moves, `wrel`, and how many orders linked to the army ended Cancel. Linked
orders are the spawn's order plus the orders on the army's worm moves. Exit 0 needs 3 warned episodes for each kind;
otherwise the exit code is 3.

On `wflee`, `peer=true` identifies an escape triggered by a nearby order member. Older logs
omit this field. `w` measures the moving army's own distance to the worm. For accepted moves
`d` measures the straight distance to the destination sent after collision adjustment.

It proves the flee and release logic on demand for each order kind. The scorecard `worm:` line counts `weaten` rows of faction armies only (`o` set); bites on neutral camp units (Renegades, `o` null) are logged and shown as `neutral N`, never as "never fled".

`wfree` (f, a, q s since its flee, nz, wd nearest worm, wn, src) = a command reached an army that worm-flee moved less than WORM_HOLD s ago although `aimod_wormonly` let it through; src names the writer (micro, or the regroup / engage march of AIOrders). A fled army walking back onto sand with no `wfree` and no `dact` row was moved by a writer neither hook sees (engine auto-attack chase, order change).

It does not prove behavior around natural worms:
the spawned worm starts at a chosen distance. It also does not tell the worm-test spawn apart from another worm that
arrives during the episode.

## Reading what the AI did

After a match (game can stay open), run `ai-mod\mod.cmd log`. The default report puts health and evidence-linked findings first, followed by faction outcomes, campaign base HP/damage per observed attack window, command sources and log-volume contributors. Parser failures and partial recovery are visible. No detected patterns does not mean the AI played well.

Use `--json` for the same analysis with all findings and coverage metadata. Use `--details` for the full report described below, or `--score` for the existing scorecard. `--all` also selects the detailed report with non-military orders. `--around MM:SS --event KIND` narrows a timeline; repeat `--event` to combine kinds. Raw faction filtering matches `f` exactly.

Health includes uncaught game exceptions and caught rule failures. Historical AIMOD-only logs report game health as unavailable. A new full archive has a `.meta.json` sidecar; source locations for step probes come only from its frozen map, never a later build's `work/crumbs.json`.

`micro` uses `mode=changes` by default: previous state is read for that army, identical states/targets/points are omitted, and the original game call always runs. `testbed/ailog.json` `micro_repeats=true` restores all observations after `testbed on`. Real command attempts (`dact`) remain complete. Entity `id` and order `oid` are match-local identities. Economy snapshots omit the truncated gauge-map text; gauge attempt/outcome traces remain.

`mod.cmd log --json --faction Corrino` lists `command_conflicts` by source and action pair. It compares successive
successful `dact` rows for the same faction and army ID within 0.5 game seconds. It counts Move ↔ ArmyFight/ArmySiege,
attacks on different known target IDs and Move reversals. A reversal means the destinations are over 90 degrees apart
from the second position, both more than two units away. The text summary shows the most frequent pair per faction. Three switches
on one army trigger a warning. Check the surrounding rows for emergency retreats or a target dying before judging a switch.

`command_repeats` counts successive accepted commands from the same source to the same army within 2.1 game seconds
(one strike interval plus frame timing). It requires the same action and target ID or the exact same Move coordinates.
`approach_repeats` includes handoffs between sources and covers a campaign tick (up to 5.1 game seconds). It counts
the same action and destination only when the army closed more than one map unit toward the original point.
Target motion alone cannot count. Check subsequent hits and arrivals before judging a retry.
In `divert` rows, `k=-6` means the army cannot fight that target. Only `k=-1` identifies a wave chase.

**Order trace (Military sieges: `sa` set, i.e. Annex, Liberate, Pillage, PillageSietch, Raze, Dismantle).** Rows of other orders are unchanged.
`arm` (str) lists the order's armies as `id/dist/b` joined by `|` (at most 24): `id` = the army's entity id (the `a`/`ent` id of `micro`
and `dact`), `dist` = integer `Entity.getDistTo` to the order's target (`-1` without a target entity), `b` = `b` when the army is in the
target structure's `siege.besiegers`, `-` when not (always `-` for a target that is not a structure). `?` = no list.
- `order` (addOrder): the existing fields plus `arm` = the armies handed to the order, with their distance, at assignment.
- `phase` (changePhase / nextPhase; `ph` = the phase before), `stop` (src = the caller) and `end` (`why`): the same `arm` = the armies still in the order at that moment.
  A jam in Regroup reads as the `stop` row (`why` Cancel, src `AIOrders.checkRegroupOrder` or the cancelling closure) with every army's distance and whether one besieges.
  `arm` is `id/dist/b`: the army's id, its distance to the target, `b` when it is among the target's `siege.besiegers` (inside the occupation circle), `-` when it is not.
  `stop` src `AIUnits.unitMicroManagement` is vanilla's fight retreat, which tests our wrapper of `getWarzonePowerBalance`; `stop` also carries `rc`, the stage of
  ours that forced that balance to 0 for the faction within RETREAT_LATCH_T (`sinc` = the siege keep, rules/heal/siegekeep.py, row `sinc` the same second; `disengage` / `trespass`,
  rules/heal/retreat.py, row `retreat`). No `rc` = another stage (`retreat` / `mbal` rows of that second) or vanilla's own balance (`fightb` b of the order). Killplan
  20261218-112940: all nine Fremen `stop` rows on Annexes (g1216 ... g4907) have a `sinc` row (fc 15-70) in the same second, and `apay` why `retreat` pr 3.
- `dspare` (rules/heal/homespare.py `home_spare`, the Defense pick of a main base (prio 10) and of a village (prio 5, checkStructures pick)): `f`, `n` armies of our Military sieges before Action left on the attack, `fc%` the home armies' forecast at the site (DEF_GATE over DEF_FC_T), `s` the defended structure. Conditions: no besieger / occupier / renegade at it; the home armies that stay (the pick without those sieges' armies) have at least ENTER x the raiders' `aimod_threat` power within LOCAL (rebels count there; vanilla's forecast skips them) in `aimod_own`; and pass the forecast gate. Live check (Harkonnen with rebels at its villages): a `dspare` row before the Defense `order` (prio 10 or 5) that would have taken the Annex's armies, and no Annex `uleave` / `end` Cancel (`stop src AIOrder.removeUnit`) from that Defense in the same second; no `dspare` while a faction besieges the site or when the home force is under ENTER x the rebels.
- `dkeep2` (rules/defkeep.py `defense-keep`): `f`, `s` the base, `oid`; once per order per 10 s. The engine's termination (`!isUnderSiege && besiegers <= 0 && occupier == null`) would have stopped our main base's Defense `Success`, and `bkstate.own_base_siege` held (the base in a fight below full life, or at-war armies at its door that its side does not hold): the stop was skipped and the order, with its every-idle-army `ArmyFight` on the attackers, stays. Live check (a ring fight at the base with no siege flag, 153731 Fremen Tabr g5030-5340): a prio-10 Defense `order` of the base with a `dkeep2` row and no `end why Success ph 1` 0.1-0.5 s after it, its `phase` rows going to Action, the base's life no longer falling while the armies stand idle; once the fight is over (no `isFighting`, the force gone) the order ends `Success`; no new prio-10 Defense `order` of the same base while it runs (no churn).
- `dquiet` (rules/heal/homespare.py `clear_idle_alarm`, the main-base Defense pick, priority >= 10): `f`, `n` armies kept out of the pick, per 10 s. Written when no active main base of ours is under a real attack (`isUnderSiege`, a besieger or an occupier: what the engine's Defense termination keeps alive; also `own_base_siege`: a base in a fight below full life, or an at-war force at its door that its side does not hold, keeps the Defense although the engine ends it within 0.5 s), `checkOrderTerminations` case Defense), so `checkStructures` made no Defense that the engine would end `Success` in Waiting within 0.5 s. Live check: no prio-10 Defense `order` with `end why Success ph 1` and no `stop src AIOrder.removeUnit` on a Resupply / Patrol / Annex order from one (140258 / 144005: 28 cycles in 14 g, 112 Resupply cancels, 18 armies off an Aynha capture); a real siege of the base still shows its prio-10 Defense with every idle army.
- `uleave` (new): one row per call of `AIOrder.removeUnit` / `removeUnits` on a siege order, written before the engine removes them, so the order still lists the army.
  Fields: `via` (`removeUnit` or `removeUnits`), `oid`, `f`, `ph`, `n` (armies in the order before), `tgt` (ent), `arm` (the leaving army / armies in the `arm` format).
  `removeUnit` is logged only for an army that is in the order, `removeUnits` only for a non-empty list (vanilla calls it empty on most order ticks). Callers: vanilla's dead-army sweep (checkOrderTerminations' closure, `removeUnits`), an army taken by
  another order (`addOrder`, `removeUnitFromOrders`), the rules' fallthrough to vanilla, and the rules' own `_order_change` removals (these also write `dstop`).
  Vanilla cancels the order in the same call before Action (phase < 5) or when it empties, so a `stop` row follows with the cancel reason. The rules `okeep` / `tkeep`
  paths take armies out without calling the engine and write no `uleave` (they have their own rows, no `oid`).
- `wfail` (siege walk-plan failure, `rules/ride.py`): `f`, `tgt`, `r`, `n`, `min%`, `far`, `sup` (lowest absolute order-army supply), `ld` (target distance to our land), `oid`, `sa` (join to the order's `end`; a Waiting `end` with no `wfail` of that `oid` was cancelled elsewhere: the termination closure or a take). Live check of the supply filters: `wfail` r InsufficientSupply with `sa` Liberate / Pillage / Annex near 0 per match (`sa` null ones are Defense / Move orders, not captures); each one's `wplan` row (same faction, within 2 s) must not say `bad`, and a `wstall` r InvalidThumperSlots may precede at most one per RIDE_BAD_T.
- `sact` also carries `fo` / `ft`: the ours / theirs sides of the last launch forecast of that target (`sfc` gate), to read against `M` / `H` (what stood there at first contact); 0 when no forecast was judged. Map `fco_t` (rules/forecast.py) holds the timely part of `ours` (armies within T) next to `fco` (committed: the given units in full).
- `join` (siege-join, armies added to a vanilla pick) carries `win`: the forecast window in s its sizing used. An owned village the gate 1d judged: the gate's own window (`siege_window`, walk + action per kind, map `sfw`), so `H` (their side) and `M` (the sized power, target `JOIN_TO` x `H` / terrain) are the side `sfc` saw; any other target: `JOIN_FC_T` (90).
- `sfc` also carries `pc`: 1 when we are at Peace / Tribute with the target's owner (the engine cancels a siege there in Waiting). A Waiting-cancelled Liberate whose `sfc` has `pc 1` settles the cause.
- `tcan` (rules/orders.py `build_term_cancel`, diagnostic): one row before each cancel of checkOrderTerminations' closure on a Military siege order: `f`, `oid`, `sa`, `ph`, `tgt`, `w` (the cancel's place among ALL `(AIOrder, ActionEndReason)` calls of the closure, Success / Fail ones too, so a Cancel never has w 0, 2 or 4; observed: 1 Shuttle refusal, 3 no units, 5 owner at Peace, 6 target can't be attacked (`cba` 0), 7 besieged by another), `cba` (canBeAttacked), `usg` (isUnderSiege), `pc` (areAtPeace). A Waiting `end` with no `wfail` and no `tcan` of its `oid` was cancelled elsewhere.
- `ocan` (rules/orders.py `_build_steal_cancel`, diagnostic): one row before the other `stop src <none>` cancel of a Military siege order, in addOrder's completion closure: a NEW order's plan finished with Success and every order before Action that still holds one of its units is cancelled (a Defense that took armies 0.25-0.3 s earlier; Hal-Al'fir g1961.8 / g1817.6 in 105315). `f`, `oid`, `sa`, `ph`, `n`, `tgt` of the cancelled order; `by` = the newest other order sharing a unit (-1 none), `bt` its AIOrderType index (2 Defense), `bp` priority, `bn` its units, `sh` units shared. A Military cancel with `src <none>` and neither `tcan` nor `wfail` nor `ocan` is a fourth path. Since 140258 the cancel after an `ocan` row is skipped for an order of >= KEEP_MIN armies that shares at most 1 / KEEP_SHARE of them (the shared armies leave it, take-keep's rule): live check, an `ocan` row with `n` >= 4 and `sh` <= n / 4 is followed by no `end` Cancel of that `oid` that second, and the order's next `phase` rows go on.
- `win` (rules/winend.py, once per match): `v` the EndReason (`Hegemony`, `Political`, `Economy`, `Supremacy`, `ConcededSupremacy`), `f` the winner's faction kind, `blk` 1 = the testbed blocks that victory (the game goes on; the row is where vanilla's own condition held), 0 = the game really ends. Hooks only the victory tests' call sites: the availability call of `State.checkVictoryConditions` (Hegemony, Political) and the second one of `ChoamMarket.checkVictory` (Economy; the first is the share alert's) read true until the row is out, and the `State.winPlayer` calls of those two and of `State.checkWin` go through `aimod_win` (a blocked victory is logged, not passed on). Every other reader of `isVictoryAvailable` (the AI's route mask included) is unchanged. Live check: `killplan` should end near the game second where the leader passes 30000 with `end: win Hegemony <faction>`.
- `elim` (rules/elim.py, once per player): a faction's elimination, the call of `State.losePlayer__impl` from `State.losePlayer`. `f` the faction kind, `v` the LossReason constructor (`Destroyed` = last base, `Assassinated`, `Forfeited`, `DestroyedNeutral`; `Dominated` / `Governed` / `Economy` / `Objective` for the losers of a win). `outro` (once per loss): the result screen the loss would open on the local client was skipped (`f` the faction). Why: `Player.loseGame` -> `loseGameFeedback__impl` -> `GameUI.displayLoseOutro` opens a `ResultScreen`, whose `get_partialPause` is true after its first update; `Game.update` ticks the game only while `get_paused()` and `get_partialPaused()` are both false, so an open result screen stops game time and nothing in the testbed clicks it away (2026-12-17 killplan 21:18: Atreides, an AI seat, lost its last base at g 2318, game time stopped at 2318.68 with the window still answering, the driver ended the match as frozen). With the screen skipped the other factions play on to the win rows (30k Hegemony or the last faction standing; `State.checkWin` ends a match by Supremacy when one team is left). Same for the human slot's faction (`humanSlot`, `ai true` keeps it AI-controlled; it stays the local `Game.me` after its loss, no seat switch is needed: the game ticks without any player alive on it). Unverified live: that the result screen was the pause (the new rows show it: an `elim` row with game time still advancing after it).
- `cfire` (rules/cfire.py): the cancel of site 6 (`tcan` w 6) of the same closure met a siege order whose target is blocked by `TCeaseFire` (zone or structure application): `f`, `src` (`order`: the closure's cancel; `camp`: the campaign's foothold capture, `aimod_cfocc` once per muster pass, `oid` null, `ph` 0), `oid`, `tgt`, `op`, `left` (s until the longest application ends; 90 = no end known), `ph`, `choice` (`wait` = cancel skipped, `drop` = vanilla cancel), `pr%` (occupation progress, Action only), `walk` (s to the nearest other village, Action only), `why` (not in Action: `short` left <= CF_WAIT_T, `long`; in Action: `gauge` wait, `pivot` drop, `noalt` wait). One row per order per CF_LOG_T s. Live check of the site: every `tcan` row with `w` 6 (`cba` 0, Cease Fire) has a `cfire` row of the same `oid` (`drop` / `long` for a fresh cast, `left` ~ 90) in the same second, and none without one. Liberate Action cancels (`end` `ph` 4-5 `why` Cancel, `sa` Liberate): classify by the row before it: `stop src` unitMicroManagement (fight retreat), `tcan` w 6 / 7 / 5, `dstop` `src` strat / drain / ops, `stop src` onEvent (owner's Peace `dstat`); Cease Fire should be the only class with a `cfire` row. Live check: an Atreides `opcast` MCeaseFire on a village a rival sieges; a `wait` row should be followed by the order's `end` only after the block, not `Cancel` at the cast. If a `wait` order ends `Fail` in Action, the Action itself rejects a blocked target: the wait is useless, raise nothing, set CF_WAIT_T 0.
- `sact` carries the launch forecast of its target (record written by rules/forecast.py for the first attack judgement of a structure within FC_KEEP 120 s that had one of our armies in it; a scan with none held the record and read `fo` 0): `fo` ours (timely armies + turrets + militia, x terrain), `ft` theirs = `fta` armies (threat in reach, at least the owner's known armies) + `ftc` turret cover + `ftm` militia as judged; 0 when none was judged. Compare `H` (militia at contact) with `ftm`, and `M` (order armies' power) with `fo`; `ft` / `H` is not like for like.
- No periodic row: the order's armies' distances are logged at every phase change, stop and end; a timer row needs per-order state and a hook point that only the rules own.
Our takes (`_take_army`) log `dstop k removeUnit` (a, oid, ph, n), not `uleave`.
Read a siege with `grep "oid : N"` over `order`, `phase`, `uleave`, `stop`, `end`. Test: `tools/test_order_trace.py`.

`--details` reports military order timelines, targets, force sizing, phase changes, outcomes, marks, rejected picks,
operations, awareness and rule diagnostics. `--all` includes non-military orders. `--around MM:SS --window 30`
shows nearby decisions; repeat `--event` to select kinds. For awareness rows, `S/V/M/L/H` mean sand, visible, moving,
losing supply and hostile zone. `raid:<kind>` identifies neutral raiders; `*` means the raid targets this faction.

Add traced functions in `testbed/ailog.json` and rebuild. Full logs and matching maps are archived in `work/logs/`
because the game overwrites `game.log` on launch. Report an incident with its time, faction and observed problem.


Kit strike rows (`rules/bkcamp`): `bcamp` act `kitwait` (the muster holds the go:
no member holds Defense Breaches; every 30 s, `el` s into the muster, `M`, `D`, `sab` Defense Sabotage held),
`kitwait` `eta` = the least kit ETA in s among Landsraad 2 members (map `bcin`, `designate.kit_eta`: seconds until the member's Intel and Solari cover the engine's Defense Breaches quote at its `getCachedResNetProd` per day x 30 s; 0 payable now, 1e9 = none can: not offered / locked / no income; the long wait applies only when `eta` + `el` <= `BC_KS_KIT_WAIT` or a kit is held / started; the kit preparer is the Landsraad 2 member with the least `eta`, replacing the most Intel), `kittimeout` (BC_KS_KIT_WAIT 600 s / BC_KS_NOPREP passed, the go starts without the kit; the timeout is sticky for the muster, map `bckto`: no `kitwait` row after a `kittimeout` of the same muster; a base under `BC_DMG_LIFE` 0.6 of its life, shared.py, waits for no kit: no `kitwait` row at `hp%` < 60, the `phase` 1 to 2 row follows the entry bars within ~`BC_HOLD`), `kring` (the assembly ring point `x` / `y`
100 from the base, `tv` turret villages counted, `key%` the bearing's score), `kstrike` (`why` bar / plateau / timeout / melt, the
commit into the base), `kwindow` (a commit or go deferred by the base's regen / armor window, `resregen`), `nowar` (a member out of war with the target, once per 30 s) and `kitend` (the trade ended the go: `lost` wave armies gone, `peak`, `dhp` the base's share taken since the strike; older logs call it `hp`, which is NOT the base's life). With a kit held or the finish urgent the go re-arms in place: a `phase` row from 2 to 2 follows (a new go time, the ring regathers, a ring under the floor ends in `kabort`), else `phase` 2 to 3.
`kstrike` also logs `ring` (the ring's present power, summed before the commit tests, so a timeout commit carries it too) and `nm` (members with armies on the ring); `near` (the power standing at the base: the larger of the ring and the members' summed `gsup`) and `pk` (its peak this go: a melt commit needs `near` under 0.9 x `pk`); its `M` and the gather row's `M` are the strongest fresh member's M that the ring tests read. `hdead` logs `d` (the mark's length in s: the doubling is readable), `ot` (order type: Resupply / Patrol) and `ph` (the cancelled order's phase). The ring-share bar and the phase bars' Da add no row (the feed rule is removed); read them as fewer `kstrike why bar` rows with `ring` >= 0.4 x M, `phase` rows from g5000 on, and `direct` n > 0 / `n80` rows after the first wave.
Gather rows (every 30 s per member while the ring gate waits): `ring` (the coalition's present power), `D`, `Da` (D - Dg, floored at 0.4 x D), `Dg` (the shared one: the largest fresh gun-cover reading any member posted for the base, `bcdg`), `M`, `Mn`, `n` (this member's armies counted at / near the ring, within 310 of the base) and `n80` (of them inside the guns, 80). The bar is ring >= 1.0 x D, or 0.7 x M, or BC_KS_DA_K 0.6 x Da. `kring` also carries `pen` (10 per member whose staging direction is more than 90 degrees from the ring's bearing: 0 = every member's march clears the guns; the ring used to be picked only away from the turret villages, 180 degrees from Fremen's staging, and its armies walked past the base). `bcamp` act `in80` (before the commit, once per army per 20 s): `a` the army standing inside 80 of the base, `d` its distance.

Every `bcamp` row carries `tf`, the kind of the faction that owns the campaign's bound base (the pass's `be`, whatever `tgt` names on a foothold row; `-` when the base has no owner): it equals the `vplan` `lead` / `bkill` act `leader` `tgt` of the campaign's faction. `bcamp` `state` rows carry `tgt` (the exact base: `id`, owner) and `cg` (the faction's campaign generation: +1 each time it binds a different base, e.g. after a Corrino base fell). Two factions on different `tgt` ids must show separate `D`/`M`/`gather` numbers and no `bcamp phase` change of one caused by the other; a lone `tgt` id for all members is the single-leader case. `ai-mod\mod.cmd log` prints `campaign target by faction` and the `kring` count. Before the go `M` leaves out armies under `BC_DEP_LIFE` / `BC_DEP_SUP` (the ring march's refill test), so M can read lower than P by the refilling armies.

`bcamp` `state` (every 60 s per faction) and `phase` rows carry `Pm` (the reachable part of `P`: what the phase entry / exit bars read; a hopeless muster returns to phase 0 when Pm < 1.3 Da) and `M` (mustered power, staging side included) and `Mn` (the part of M within BC_M_R 450 of the base), always. Comparing them shows how much of M stands at the base; no bar reads `Mn` (the go ends on the trade, `kitend`).

Base-kill instrumentation (logging only, always on; `rules/bkcamp/member.py`, `numbers.py`):
- `bcamp` `act: bcp` (one per campaign pass of a faction in phase 2 = the go, at most one per 4 s): `tgt` (the base), `life` / `lifemax` (the base's raw hp, whole numbers; `hp` stays the rounded percent of the state row), `n80` (this member's armies within 80 of the base, harvesters excluded), `D` (the shared D), `Dg` (the base's gun cover, this member's reading of the forecast's cover term), `Da` = max(D - Dg, 0) (the defender's army part). Coalition armies inside 80 = the sum of `n80` over members' rows at that time.
- `bcamp` `state` rows (every 60 s) also carry `Da` and `Larm` (the leader's armies within 450 of its base), and `kp` / `kk`: the entry / go bar (x Da) in force
  (1.65 / 1.5, or 1.2 / 1.25 for a leader at >= 18k hegemony or within 10 days of winning). `phase` rows add `late` (the hegemony-race pair) beside `urg`.
- `window` rows (Plan B shadow): per faction, `Da` under half its running median for 60 s. `w: open` when the 60 s are met (`t0` = when it started, `dur` = 60), `w: close` when `Da` is back over half (`t0`, `dur` = the whole window, `g` = its end). Also `Da`, `med` (the median), `tgt`, `f`. The median is a frugal tracker (x1.03 / x0.97 a pass, frozen while `Da` is under half of it), seeded by the first `Da`. A window still open at the match end has no close row. Every member logs its own; `razecheck` merges them.
- `mudead` row: the campaign muster walks an army to a staging structure with no free cell beside it (`_slot_test`) by a plain move instead of a Patrol order. Fields `f`, `s` (the staging structure), `a` (the army). At most one per structure per 30 s. No row = no army hit such a staging structure; the Patrol-cancelled-in-Waiting strict finding should stay at 0.
- `sfire` (rules/sdiag.py, every 5 s per target in Action on an enemy structure while an at-war army stands within 130): tgt, mb, cv (forecast cover at tgt), n / ni (attackers within 130 / 80), dn (owner's armies within 130), ah (attackers' summed life), `ao%` (summed offensivePotential x100), tl / tm (target life / max). Reader: `mod log --score` 'siege fire'.
- `capyield` row: a campaign capture took an army out of its Patrol / Discovery order (`removeUnit`, also logged as `dstop`). Fields `f`, `a`, `mission` (the capture target), `ot` (order type: Patrol or Discovery), `oid`. At most one per army per 30 s. Count them against the strict finding "Military order overlaps a recent campaign capture assignment".
- `disc` act `noslot` (rules/disc.py discovery-gate, tgt + army, once per 30 s per event): vanilla's slot search beside the world event found nothing (or `findPositions` returned null), no order made. Live check: `mod log` shows no `waiting_cancel` / `order_churn` finding for Discovery; `stop src <none> ph 1` Discovery rows go to ~0 and no Discovery `end` ph 1 within 1 ms of a `launch`. Rally: no `waiting_cancel` for `Patrol(ent.LocalSietch)`; after the `hdead` row for a structure no `rally` Patrol order targets it until the mark ends (a handful of cancels per episode: the 5 that make the mark). Supply floor: `disc` refusals with `ar` < 50 (arrival share under vanilla's 50%) and a `disc` act=launch row (tgt, army, `sr`) per launch; ph-3 Discovery cancels (`stop src <none> ph 3`) fall to ~0, and a cancel whose last `sr` launch row is >= 50 means the cause is not supply.
- Re-arm in place (live check): after a `kitend` the next `phase` row of the base is 2 -> 2 (kit or `urg`, and max(M, Pm) at the go bar with M >= `BC_GO_NEAR` x Da; else 2 -> 1, no regroup) with a later `kring`, then `kstrike` or `kabort`, never silence while the plan stays level 2; no 2 -> 2 row when `bcamp` `nowar`, a level drop (`vplan` lvl < 2) or `kwindow` holds.
- Mustered power is power the muster can take (live check, killplan): the go's `bcamp phase` 1 -> 2 row carries an `M` the muster could claim (not on a heal trip). Expected: ring + `arr` at the first `gather` row of a go >= 0.5 x `M`, fewer `skip busy` rows in the 150 s after a `phase` 1 -> 2 (< 1 per member army), no `kabort` with `ring` 0 and `arr` 0; a longer muster (more `phase` 0 / 3 -> 1 time, `muster` rows) is the price. If a go still starts with ring / `M` < 0.3, read its `skip` rows by `why`: `refill` rows at `d` > 450 mean the march drains supply, `busy` rows with `d` rising mean a vanilla Resupply trip after the claim lapsed. The muster claims armies at life >= 0.6 / supply >= 0.5 (`bkfree`), so `heal act detour` rows for an army of a member in phase 1-2 with life 60-90% should be gone and `stay why campaign` rows appear for them; below the floor `skip refill` plus a vanilla Resupply remain. A `skip` row carries the army's life and supply share (`hp` / `su`, percent; `su` 100 without supply): a `refill` with `hp` under 60 is the life floor (the ring was in a fight), with `su` under ~15 on the ring (or 50 off it) the supply floor (the wait cost the ring its supply).
- Departure sync (live check, killplan, two or more members that can walk to the base): every member's `approach` row of a go has `walk` (its stack's s to the ring), `left` (s to the planned arrival) and `wait` (s held after the go time); `wait` = the longest `walk` less the member's own, so the first `approach` of the go is the member with the longest `walk` and `left` is about equal on every member's first row; the stacks' `onring` rows (`since` = s since its `approach`) fall within a few s of each other. Compare `onring` `since` with `walk`: a stack far under it idles at the door (the speed constant is too low), far over it arrives after the others (too high). `kabort` / `kstrike` `s` is the time since the planned arrival (negative `s` never logs a `kabort`); `kstrike` `why arrive` follows the first `onring` rows within one pass when the ring holds the floor.
- Campaign Supply Drop credit (live check, killplan, a member at plan level 2 holding a drop): `sdrop see why basekill` shows `n`
  >= 3 within 250 of the base before the strike and a `sdrop act cast why basekill` follows within one pass (never `n` 0 for
  a whole go while armies are `approach`ing); the wave's first `gather` ring comes after the cast and `skip why refill` stays
  near 0 for armies with 15-50% supply. Without a held drop (`opbuy` shows none) the old
  0.5 floor holds: far stagings stay out. If the cast never comes with the drop held, read `n` / `z` in the `see` rows first.
- Supply projection (live check, killplan): after a go's `approach` rows the `skip why refill` rows of its armies stay near 0 at d under 450; a `refill` skip then names an army that cannot arrive above 15% of its max supply or is under 60% life. `nogo low` and `phase` 1 -> 2 `M` drop for armies whose off-land walk exceeds their supply (far stagings, Smugglers, hold the muster back: read their `muster` rows); each go's first `gather` ring + `arr` stays >= 0.5 x `M` and `arr` converts to `ring` (ring at the next `gather` row >= 70% of the earlier ring + arr).
- `bcgo` (rules/heal/picks.py, diagnostic): an army the base-kill campaign claimed within 60 s (map `bcmc`) went past the campaign hold of vanilla's checkUnits Resupply pick (`stay` why campaign did not keep it). Fields `f`, `a`, `age` (s since the claim; > 8 = CLAIM_TTL lapsed: the muster stopped renewing it, read its `_arrive_gate` / `ffcap` exits in muster.py), `hp%` (< 25 = LIFE_CRIT), `sup%` (< 15 = DR_HOLD_SUP). One per army per 30 s. Live check (killplan, Smugglers 151125 g1955-2055 / 050843 g1768 pattern: muster armies at 95-100% supply on `Resupply(1,1)` mid-march, 3 cycles of muster Move -> Resupply -> `selfsup` -> Move): every such Resupply order has a `bcgo` row of its army just before; `age` <= 8 with hp% / sup% above the floors means another path issued it (fight retreat reads `warzone.getFactionUnits`, not checkUnits).
- No wait on enemy land (live check, killplan with a go): no `krdv` row, no `rdv` field; no army stands still off our land before the strike: `gather` / `nogo` `due` is the planned arrival, `skip why refill` rows of the go's armies are near 0 (they leave at full supply from their own ground and do not wait), no Resupply order (`bo` 4) on a go army between its `approach` and the `kstrike`. A member with every army `gfar` shows `gofoot` then `footcap` / `footgo` / `footann` rows (its walk is extended by Annexing, no `approach` until a village brings the base into reach); its first `approach` after that has `left` under its `walk` (it joins late: the planned arrival is fixed).
- Arrival plateau, war and regen window (live check): `kstrike` `why plateau` (or `bar`) with `s` under 300; a plateau under the floor logs `kabort`, never a 300 s wait. `bcp` rows with `n80` > 0 from a faction that has a `bcamp nowar` row in the 20 s before must not exist; `nowar` rows follow a `fpeace` / `treaty narrow` with the target. `bcp` carries `resregen` and `barm` (base attributes 523 / 497): `resregen` > 0 together with a rising `life` (66.7 hp/s) and a `cnr` row `SpacingGuildRessources`; no `kstrike` / `bcamp phase` 1 -> 2 while `resregen` > 0 (`kwindow` rows instead). Force the strike path with `killplan`; the `razecheck` reads below stay valid.
- Thin strike and melt (live check, killplan with a leader): every ring that holds the floor (`kabort` / `kstrike` `need`) strikes: `kstrike` `why` plateau / timeout / melt with `ring` >= `need`, never a `kabort` with `ring` >= `need` and `arr` + `ring` >= `need`; `kabort` only with ring + arr under `need` (165117: 6 of 6 goes ended in `kabort`, two with `ring` 2.1-2.5 x `need`). `melt`: `kstrike why melt` follows `gather` rows whose `ring` fell from its peak (the `retreat` / `heal` rows of the ring's armies in the same 60 s). Then `bcp` `life` falls (a strike is progress at any size: the base keeps its damage).
- Kit slot (live check): with the preparer's `ophold` showing `slots` = held ops and `started` without MDefenseSabotage, one `opcell` `why kitdrop` (drop = the newest held op that is not Gear Sabotage / Supply Drop), then `ophold` `started` has MDefenseSabotage within ~60 s; no `kitdrop` for a member without a fresh Landsraad 2 post or while Defense Breaches is started / held; the `kitwait` rows end well before `el` 600.
- `razecheck`: Defense Breaches reads raw `life` of the `bcp` rows (hp/min; the percent fallback for old logs prints `%/min`).
- `tools/razecheck.py` prints `metric` lines after the grades (not graded): siege rate (base %/min while a coalition army stands inside 80, mean / peak armies inside), armies lost per 1% of base (`odead` of coalition armies within 250 of the base), strike-window seconds and base % lost per minute inside against outside windows. An archive without the new rows prints `no-data`.

Filtering `log --raw` rows by game time: match the field as `, g : ` (hunt start rows also carry `ng : `, and a split on `g : ` takes that one and silently drops the rows).

### Data contracts and exports

`--entity ID` includes nested entities, numeric village targets, parent structures in `open` and `bdead`, order
rosters and army ID lists in `open`, `occ`, `mflux` and `sact`. Only IDs recorded in the log can match.
`--order ID` matches only `oid`. Clock resets greater than one second split concatenated logs into sessions, so reused match-local IDs do not
merge. Default feedback and JSON analyze each session separately; detailed views require `--session N` when several
sessions exist. Logs without a detectable reset cannot establish a match boundary. App seconds are never used as
game seconds in feedback timing metrics. Missing game clocks are reported; unfamiliar or null order-end reasons
appear under Other, with exact reasons in JSON.

Feedback JSON uses `schema_version=2`. `--events-jsonl` emits one normalized record per AIMOD row, with record schema
version 1, full source SHA-256, physical source line, session, parse status and validation errors. Its deterministic
`record_id` is the source hash plus line number; valid entity/order IDs are integers. Non-finite values become null
and carry validation errors. Failed parser rows retain a raw excerpt; the archived source preserves exact evidence.
The feedback reader checks every row against the log contract of the build that wrote it
([LOG-CONTRACT.md](LOG-CONTRACT.md)): kind, field set and field types. Logs archived before that contract keep the
16-kind required-field checks. Invalid or partially recovered records stay out of behavioral metrics. Field checks do not prove that every event was
emitted or reached disk. Actor/order ID coverage is a fraction, including mixed legacy records.

Add `--strict` for scripts: output is still emitted, then exit status 2 signals parser/schema damage, missing core
game clocks, invalid UTF-8, archive integrity failure, logged game/rule errors, or no selected records. Behavioral
warnings alone do not fail it. A passing check does not prove AI quality.
For example, `mod.cmd log --events-jsonl --entity 7729 --event dact --strict` exports one army's command attempts.

Press rows (AI-POLICY 5b): a `strat` act `drop` carries `rw`, raid's last verdict on the pressed village (`gap`, `def`,
`dfn`, `gauge`, `await` = faction gates; `annex`, `nolist`, `pre`, `far`, `ready`, `weak`, `home` = candidate stage;
`late` = passed the candidate tests, see raid's `refuse` row; `start`; `-` = none). A `raid` act `start` carries `pr`
(the launched village is the press) and `pa` (press age in game s, the press-to-order lag). A `raid` act `abort` why `weak` carries `H` = the forecast ratio x100 and `M` = ABORT x100 (before: ints of ratios, always 0). Joint press (AI-POLICY 5b,
rules/joint.py): `strat` rows (and the drop row) carry `jp`, the other plan members' power credited at the pressed
village (0 = none); `bkpress` carries `jn` (leader villages with a credit this scan) and `jp` (the largest). Live: two or
more members' `strat` `tgt` / `raid` `start` on one leader village within ~60 s, `jp` > 0 on them, `weak` drops down.
`bkpress` `reach` counts leader villages with NO spare army in the reach; `ar` / `ay` are our armies within the reach of a
leader village and those that pass `_launch_ready` (pairs, summed over the villages: `ar` > 0 with `ay` 0 = the gate empties it
(supply budget, order, claim, campaign); `ar` 0 = no army near), `bq` / `bh` ours x terrain + joint and their side at the best
village (`best` = `bq` / `bh` x 100); `as` = of those armies the ones the supply budget alone refused, `am` = of `as` those whose
max supply would walk the leg from our land (a refill is their gate; `as` - `am` are out of reach even full; `ar` - `ay` - `as`
fail life / order / fight / claim / campaign). Village reach (`annex/scoring.py` `LV_*`): `bklv` (f, lead, n neutral Annex candidates
scored x `LV_W`, r = our land's distance to the nearest leader village, w = the walk of our armies, SD_VAN_K x mean max supply /
(SUP_U x VSUP_PATH), nc = neutral Annex candidates vanilla listed, dm = the nearest of them to a leader village) per 60 s for a
level-2 member whose land is farther than `w` from every leader village; live: `nc` 0 or `dm` > `w` = vanilla lists no stepping
stone (zone reach), else a neutral village annexed within `w` of a leader village (`order` Annex tgt `o : null`), `r` falling
below `w`, then `raid` `refuse` why `ready` n > 0 / `strat` `post press` on a leader village. The `bkden` drop keeps a steer
stone only when Authority - its cost >= the reading's `need` (check `order` Annex on a stone only with `au` - cost >= `footx` `cm`).
Ownership counts per
faction and minute: `.venv\Scripts\python.exe tools\ownership_report.py LOG [--by-minute] [--json]`
(`tools/ownership_report.py`).

For `--faction`, a row's explicit `f` takes precedence. Without `f`, the filter includes damage and kill
participants, the previous and new owners for `sown`, the victim's owner for `weaten` and the army or structure
owner for `rsfull` and `rsnoslot`. A death can also match the last damage source (`lasts`). Only `kl` identifies
the recorded killer. The same incident can appear in several factions' reports. Use the unfiltered log for match totals.

Format-3 archives preserve original bytes, including line endings. The `.meta.json` sidecar binds the full content,
source map and metadata by SHA-256. Writes use atomic replacement; an orphan or damaged archive is never reused as
verified. These checks detect accidental corruption, not deliberate modification of both data and digests.
Launch metadata is checked separately against the recorded pack, installed boot hashes and log time. Editing a
rule during a match can invalidate its source locations while the archive retains the installed scenario and outcome.
Step-probe source locations require verified content binding and a matching installed build. Legacy format-1/2
sidecars remain readable but their maps are withheld as `legacy_unbound`; unknown provenance is reported and alone
does not fail strict mode. Concatenated sessions never share one sidecar's source map.

## Goal transport (read-only)

A goal tells an AI faction which outcome to pursue, such as "capture village 1304". This slice only delivers and
acknowledges goals: the game reads them, checks them and logs the verdict, and the AI still plays vanilla (plus our
rules). Code: `tools/rules/goals.py`, `tools/goalfeed.py`,
`tools/goalspec.py`.

1. `mod.cmd testbed on` with the game closed.
2. Start a match. Within `GOAL_POLL_T` (5) game seconds of the first AI tick, `game.log` gets
   `AIMOD {e : gsess, tok : ...}`: this match's token. A loaded save gets a new one. `gsess` comes before the P
   macro: a goal for the player's faction (Harkonnen in `wormtest`) written then is `rejected faction` (not an AI
   yet), and the game reads the file again only when it changes. Write goals after P.
3. Pick a target id: entity `id` values in the log (`mod.cmd log --raw`, any `tgt` or `a` object of a village).
4. While the match runs, from `ai-mod`:
   - `mod.cmd goal set Harkonnen 1304 --priority high --expires 1200 [--match TOKEN]`. `--expires` is the game
     time the goal lapses at, not a duration; leave it out for a goal that lasts the match.
   - `mod.cmd goal clear Harkonnen`
   - `mod.cmd goal play script.json`, where the script is `[{"at_real_s": 0, "update": {...}}, ...]`, written at
     those real-time offsets. A script update is sent as given (plus `v` and the next revision unless it has one),
     so it can carry what the hook must reject.
5. Read the acknowledgments: `mod.cmd log --raw --event gack` (or search `game.log` for `gack`), and the goal's
   effect on the Annex scans: `--event gfx`. A target the faction scores shows up in its `ascore` rows (`tgt`).

`work/goals.json` is `{"updates": [...]}` with the latest update of each faction and slot (`goal`: set / clear, `rules`:
op rules, so one never drops the other); `work/goals.state.json` counts revisions per faction (one counter for both
slots; the game judges stale per slot). `mod.cmd goal rules FACTION [--ban VICTIM[:UNTIL]]... [--base REV]` replaces a
faction's adviser list by hand. Look for `rpoff` src adv on removal or replacement and `rpon` src adv for each new
or changed ban before `gack` op rules accepted. Expiry logs `rpoff` separately. An attempted declaration logs
`rpblk` by adv. The scorecard live checks print one
`roleplay adviser A->B` line per entry. `goalfeed.publish` holds an OS lock on `work/goals.lock` around its read-modify-write, so several
sidecars (one per faction) and `mod.cmd goal` never drop each other's entry; `tools/steer/stress_publish.py` checks it. Both outlive the match, so an old update is accepted at the next match's first poll unless
its updates are pinned with `--match`.
`check-worm` and `check-lardah` move a leftover `work/goals.json` to `goals.previous.json` before launch.
For a manual match, stop any old publisher and preserve unpinned goals under a distinct backup name
before starting. Use the new session token for updates.

Events:

- `gsess` (tok): a new State (match start or load); polling starts.
- `gack` (f, rev, status, why, op, kind, tgt, exp), once per faction and revision: `accepted`; `rejected` with `why` the
  first failed check (`shape`, `faction`, `revision`, `stale`, `field`, `version`, `match`, `expires`, `op`,
  `goal`, `kind`, `priority`, `target`, `changed`, and `observed`; op `rules` adds `base` (baseRevision not an integer
  >= 0), `stale` (also baseRevision behind the last accepted rules revision) and `rule` / `scoped`, the reject of
  `aimod_rpadv`; `kind`, `tgt`, `exp` are null for it); `duplicate` (why = its first outcome) for the same revision
  with the same content. The order and rules are in the `rules/goals.py` docstring. `f` is absent for an
  unknown faction; `kind`, `tgt` and `exp` echo only valid-typed values, never the file's text.
- `gfile` (why, sz): `size` (over `GOAL_MAX_BYTES` 4096, not read), `read` (the read failed: retried next poll),
  `json` (doesn't parse), `format` (not `{"updates": [...]}`). Logged once per file version.
- `gfx` (f, st, rev, tgt, and sc0 / sc, n or need / qty): in an Annex scan of a faction with an unexpired
  accepted capture goal, `boost` when the target is a candidate (its score sc0 became sc = sc0 x `GOAL_W`: 3 normal,
  10 high), else `nocand` (n candidates); `lead` (a high goal only, after the Annex value's rescore) when the target is a valid
  candidate and leads the choice (sc0 its score before, sc after: raised to 1.01 x the best other, or unchanged when already ahead); `wait` when the target is the best pick but unaffordable and `aswap`
  leaves it standing (need = the first resource it lacks, qty = how much, `?` / 0 when the game gave none). At most one row per status, faction and `GOAL_LOG_T` 30 game s.
  `holdend` (f, rev, tgt, qty, age): the hold stood `GOAL_HOLD_MAX` 300 game s with
  the missing qty not shrinking, so it ended for good (`aswap` resumes; the goal stays a score weight). Logged once per goal.
  An update is rejected whose `observedGameS` is not a number or is more than
  `GOAL_STALE_MAX` 120 game s before game time: `gack` rejected, why `observed` (`stale` already means a revision
  not above the last accepted one).
  `expired` / `invalid` (f, rev, tgt, age; kinds in goalspec.KINDS): each poll revalidates every held goal, file change
  or not. A goal past its expiry is dropped (age = s past it); a targeted goal whose village left State.villages is
  dropped (age 0). Only `capture` is a kind (goalspec.KINDS): another kind, or a target the faction already owns, is
  rejected (why `kind` / `target`). `logfeedback` reads the rows back as `goals` (per faction and revision: ack, progress
  counts, outcome done / held / expired / invalid / holdend / rejected; `done` = a capture whose village was not the
  faction's at the ack and is at the last row naming it).

### Requests (v3)

A request is one exact action the faction's game-side owner executes once or explains. It is not desired state: the capture goal (`goal` slot) and
the adviser bans (`rules` slot) stay versioned state; a request lives in its own `request` slot. Code: `rules/goals.py`
"Requests", `goalfeed.py`, `steer/requests.py`.

- Update (v 3, op `request`): `match` (the `gsess` token, required), `observedGameS` (within `GOAL_STALE_MAX` of game time),
  `expiresGameS` (ahead of game time, at most `REQUEST_MAX_S` 600), `baseRevision` (exactly the request slot's last accepted
  revision), `requestId` (positive integer, rising per faction), `action` (`kind` in `REQUEST_KINDS`, keys from `ACTION`).
  Only `request` is v 3. Admission is the `gack` (op request, kind = the action's kind); a refusal's `why` adds `request`
  (id below the last), `action`, `busy` (one in flight per faction), `unsupported` (no owner executes the kind in this build).
- The same id again with the same action gets `duplicate` and the recorded phase as `why`, and nothing runs; another action
  under the id is `rejected changed`. The publisher numbers ids, so a retry cannot happen by accident.
- `gcap` (`rq`, `cmd`, `v`), logged with `gsess`: bit i of `rq` = `REQUEST_KINDS[i]` has an owner in this build (`proposeTrade` bit 0 in `rules/tradegoods.py`, `allocateBallot` bit 1 in `rules/ballotreq.py`, `probe` bit 2 in `rules/goals.py`; mask `7`), `cmd` is the v4 command executor mask (see below; mask `63` when all 6 are installed), and `v` is the highest accepted goal-file version (`4`). Check the actual masks for older builds.
- `greq` (f, rid, rev, st, why, owner, eng, link, cost, nx, late), one per stage: `attempt` (recorded before the engine
  call; a request is taken once, so a crash can only leave it `unknown`, never run twice), `sent`, `settled`, `refused`,
  `failed`, `blocked` (why `control`: the faction stopped being mod-controlled AI), `expired` (lapsed before an owner took
  it: nothing was done), `unknown` (taken, no report by its expiry), `effect` (what the owner later observed).
  Stages only advance: a stage behind one already seen is logged `late` 1 and changes nothing, so a synchronous answer
  seen before `sent` is reconciled. Expiry withdraws only future work: nothing sent is cancelled, no treaty revoked.
- Publisher: one request per faction is in flight (it stays in `goals.json` through unrelated writes); later ones queue in
  `goals.state.json` (at most `MAX_QUEUE`) and are cut on game time. `ack_request` / `finish_request` / `new_session` move it.
  A file over 4,096 bytes is refused before any state advances; a failed replacement restores the previous state file.
- Live check: `mod.cmd goal request FACTION --match TOKEN --observed G --expires G` (kind `probe`), then
  `mod.cmd log --raw --event greq`: `attempt` then `settled`. Through the sidecar: `mod.cmd steer --faction Atreides
  --provider scripted --probe-menu --plan plan.json --live` with a step `{"at": 0, "request": {"kind": "probe"}}`.
- `allocateBallot` (`rules/ballotreq.py`, rows `greq` + `cnact` act `request`): action `{"kind": "allocateBallot", "council": N,
  "resolution": KIND, "choice": FACTION or yes / no, "votes": V, "maxInfluence": M}` (exact shape: `goalspec.check_action`).
  `council` = the `n` of `cnf` / `cnasm` / `cnest` + 1 (the council that closes next). The executor runs once, when the
  faction's own Votes phase starts, so the request must be ADMITTED before the council opens (the council clock pauses the
  game clock). The game logs `cnest` why `soon` once per council 270 s before it opens (`CN_SOON_S`) and the sidecar's
  `BallotMenu` (`steer/menus.py`, on by default, `--no-ballot-menu` removes it) offers one entry per eligible candidate from
  then until 60 s before the opening. `greq`: `attempt`, `sent`, `settled` (cost = the Influence the whole ballot pays,
  link = the council) or `blocked` why `council` / `resolution` / `choice` / `votes` / `cap` / `room` / `cost` (the live
  ballot is restored) or `failed` why `engine`; a blocked request leaves the faction's own ballot to its objective. Live
  check: scenario `pivot4` (`ai-mod/docs/TESTBED.md` scenarios), after the first `cnest` why `soon` of the match:
  `mod.cmd goal request FACTION --kind allocateBallot --match TOKEN --observed G --expires G+300 --action '{"council": N,
  "resolution": "DuneGovernor", "choice": "Fremen", "votes": 40, "maxInfluence": 40}'`, then `greq` `attempt` `sent` `settled`
  and the `cnv` row of that council: `v` 40 for FACTION. Unverified live: whether the file poll runs while the council
  pauses the game clock (an admission inside a council is only seen after it) and what the engine charges per vote
  beyond the free ones (`cnact` `inf2` of the request row).

### Commands (v4)

Delegated commitments use v4 `op: "command"` in its own per-actor `command` slot (game map `goalcmd`), released immediately on admission once the owning rule stores the durable commitment. Code: `tools/goalspec.py`, `tools/goalfeed.py`, `tools/rules/goals.py`, `rules/councilpledge.py`, `rules/tradepledge.py`, `rules/peacepledge.py`, `tools/steer/interface.py`.

- Envelope (`v: 4`, `op: "command"`): `match` (required `gsess` token), `faction`, `revision`, `baseRevision`, `decisionId` (positive monotonic int), `policyRev`, `expectedRev`, `observedGameS`, `expiresGameS`, and validated `action` (`goalspec.check_command_action`).
- Executors advertised in `gcap.cmd` (`goalspec.COMMAND_CAP_BITS`, mask `63` when all 6 are installed):
  - `pledgeVote` (bit 1, `rules/councilpledge.py`): `{"kind":"pledgeVote","council":N,"resolution":KIND,"choice":{"faction":F}|{"support":bool}|{"abstain":true},"votes":V,"maxInfluence":M}` (`votes` positive multiple of 10, or 0 for `abstain`; `maxInfluence` caps the whole ballot).
  - `quoteTrade` (bit 2) & `commitTrade` (bit 4, `rules/tradepledge.py`): exact Normal resource quote (`peer`, `give`, `ask`, `direction`: `"send"` | `"receive"`, optional `style`/`treaties`) and 1-turn commitment (`quoteId` or canonical terms, optional `maxAttempts`).
  - `seekTruce` (bit 8), `keepPeace` (bit 16), & `reviseDecision` (bit 32, `rules/peacepledge.py`): Normal truce / peace protection (`peer`, `by`, `keepUntil`, `maxInfluence`, optional `standDown`/`strict`; or `peer`, `until`) and atomic revision/withdrawal (`id`, `expectedRevision`, `replacement` or `null`).
- Publisher & session discipline: `goalfeed.command_update` / `publish` / `ack_command` / `finish_command` enforce the 4,096-byte file cap across all factions (`CapacityError` preserves prior state), serialize writes under the publish lock, and require explicit `adopt_session` on a new `gsess` token (resetting per-slot `baseRevision` and dropping stale queued work). The `mod.cmd goal` CLI covers `set | clear | rules | request | play`; v4 commands are published programmatically via `goalfeed.command_update`, `Sidecar.publish_command`, `FactionInterface`, the chat panel, or the MCP server.
- Log rows: `gack` (`op: "command"`), `gcmd` (lifecycle stages for voting, trade, and peace commands), and `cnplg` (pledge ballot mutations); see [LOG-CONTRACT.md](LOG-CONTRACT.md).

The game reads the file when its size or whole-second mtime changed; `goalfeed` makes every write's mtime a second
later than the last. Latency is up to `GOAL_POLL_T` game seconds after the write (1.3 real s at the 3.78 game s per
real s of a `wormtest` match). Live (2026-12-15): the path resolves from the game, and each ack came 0.0-0.7 real s
after its write, measured to +-1 s (`gsess`'s token pins the log clock to whole wall seconds).

Pause and save/load (`tools/goalcheck.ps1`): while paused (Space) the game makes no poll: a goal
written then got no `gack` in 20 real s at a frozen game time, and was accepted 1.4 game s after resume. The console
command `save` (`Save.quickSave`) and then `reload` (`Game.restart`: loads `PREFS.lastSave`) load the match in about
9 s. The loaded game starts paused and logs nothing until Space. Then it logs a new `gsess` with a new token, and
the file's last update, an already accepted revision, is accepted again at the first poll. To rerun, from `ai-mod`,
with the game closed and `testbed on wormtest` installed, start these two together:
`mod.cmd match 7 *> C:\ct\w\gm.txt` and `pwsh -File tools\goalcheck.ps1 -MatchOut C:\ct\w\gm.txt`. The
script sends keys with match.ps1's method (US layout scan codes, `/` opens the console) and prints each step's rows.
It reads game.log with ReadWrite sharing: the running game holds the file open for writing.

## Steered match (LLM sidecar, chat panel & MCP, `tools/steer/`)

An outside process follows `game.log`, normalizes schema-declared integer fields (`steer/normalize.py`) across live, replay, and >4 MB backward session catch-up, builds a digest of one faction (about 0.6-1.5 KB, hard cap 4 KB), freezes menu snapshots before provider calls, and publishes capture goals, declaration rules, v3 requests, and v4 commands through `goalfeed` with explicit `adopt_session` on match changes.

Command: `mod.cmd steer ...` (the same as `python tools\steer ...`). It is a `mod.cmd` subcommand because the other
goal tools are (`mod.cmd goal`), the venv python is picked up, and the game paths resolve from `ai-mod` whatever
the current folder is. One steered faction per run (`--faction`); the other factions are the control.

1. Dry run over an archive (writes nothing; use it before every live match, and to compare providers on one log):
   `mod.cmd steer --faction Atreides --provider random --seed 1 --replay work\logs\X.log [--lines 5000] --digest-log C:\ct\w\d.jsonl`
   The report is JSON on stdout: events per game hour, calls, digest bytes, edits accepted, guard rejections by reason.
   A replay has no game, so an accepted edit gets a synthetic `gack` (goal shown as accepted and progressing) and
   `--sim-latency` (30 game s) stands for the provider's delay.
2. A live match,
   the game running, the log of this match being `game.log`:
   - `mod.cmd steer --faction Atreides --provider random --seed 1 --live` (the noise control),
   - `mod.cmd steer --faction Atreides --provider claude --live` (needs `ANTHROPIC_API_KEY` or `ant auth login`;
     `--model claude-sonnet-5-5` for a cheaper model; the default is `claude-opus-5-5`),
   - `--provider none --live` builds digests and counts the calls it would make, and never writes a goal.
   Start the sidecar BEFORE the first AI tick, or pass `--from-start`: it pins its updates to the match's `gsess`
   token. Check for unpinned goals before a manual launch as described under goal transport.
   It stops after `--idle-exit` real s (600) without rows, `--max-real-s`, or Ctrl-C, and prints
   the report. It never launches or closes the game.
3. Outputs: the report; `work/steer/<faction>-<provider>-<time>.ledger.jsonl` (every decision: edit, trigger, why, the
   metric it expects to move and its review time, then `hit` or `miss`); `--digest-log` (digest and events of each call).
4. **Private skirmish chat panel (`--chat-port`, `tools/steer/chat_panel.py`):** add `--chat-port 8765 [--local-faction Fremen] [--persona honorable|opportunist|pragmatic|ruthless] [--spectator]` to `mod.cmd steer ... --live` to serve a localhost-only (`127.0.0.1`) HTML+JSON panel backed by `DialogueCoordinator` (`steer/dialogue.py`), `FactionInterface` (`steer/interface.py`), and `steer/personas.py`. Binds speaker identity and `HostPermissions` server-side outside player text; `--spectator` or human takeover returns HTTP 403 on `POST /api/message` with zero mutation.
5. **Local MCP server (`tools/steer/mcp_server.py`):** pure-stdlib stdio JSON-RPC 2.0 adapter exposing the 11 faction-scoped `FactionInterface` operations (`readPair`, `quoteTrade`, `commitTrade`, `seekTruce`, `keepPeace`, `readCouncil`, `pledgeVote`, `readCommitments`, `reviseDecision`, `getResult`, `reply`) with explicit input/output JSON schemas and `SeatControllerLock` (one controller per seat; late replies rejected with `controller_replaced`):
   `.venv\Scripts\python.exe tools\steer\mcp_server.py --faction Harkonnen [--match TOKEN] [--spectator] [--controller-id ID]`

The live sidecar reads a complete batch of log lines before asking for an edit. A `dstat` transition involving
the steered faction signals war or peace. A rejected offer or declaration alone does neither. A newer capture
revision during a call invalidates a pending set or clear, independently of the adviser rules revision.

Guards the sidecar enforces (Step 1; numbers are proposals, `--dwell`, `--window`, `--stale-s`, `--budget-goal` override
four): digest freshness, a valid `expect`, a target from the digest, no edit while the goal is progressing (a P0 event
lifts that), a named trigger, dwell 180 s, no return to a dropped target for 600 s, 2 goal edits per 600 s, lock for
900 s after two misses in a row. A `clear` and a `noop` are free. A game-side `gack` rejection marks the ledger entry
`game:<why>`. Providers: `none`, `random` (same menu and guards, the noise control), `claude` (Anthropic SDK, structured
output). The SDK is imported only when `claude` is chosen. A local model is another class in `steer/providers.py`.

**Adviser rules (op `rules`).** Besides goals, a steered faction may edit its adviser `forbidDeclaration` list. The digest's
`rules` block gives `rev` (the faction's last accepted rules revision, the `baseRevision` an edit must carry),
`victims` (other factions with a `bthreat` row in the last 900 game s), `items` (`id`, `to`, `until`, `src` adv = editable,
scn = the scenario's, read only) and `max`; `budget.rleft` is the rule budget left. A reply lists changes (`add` victim +
`until`, `change` id + `until`, `remove` id; `until` null / 0 = the whole match) and the sidecar publishes the complete
resulting list (`goalfeed.rules_update` + `publish`). Guard refusals: `stale` (old view or `rev` not current), `rule`
(scenario rule or unknown id, victim not in `victims`, a second rule on one victim, more than `goalspec.MAX_RULES`,
`until` not after the digest's game time), `trigger`, `nothing` (no net change), `dwell`, `budget` (3 changed rules per
600 s, inside the 4-edit total; one batch of four is refused whole). `--no-rules` removes the menu; `--budget-rule N`.
`--provider scripted --plan FILE` plays a timed plan of rule edits (`testbed/steer_plans/roleplay_adviser.json`), `--heartbeat S`
shortens the idle call period so the plan keeps time. A dry run applies its own accepted edits to the table.

**Adviser rules live check** (scenario `roleplay_adviser` = `fast` + scenario ban Atreides->Harkonnen; about 13 min). Start the
match through Steam after `mod.cmd testbed on --scenario roleplay_adviser` (the usual flow), and BEFORE its first AI tick run
`mod.cmd steer --faction Atreides --provider scripted --plan testbed\steer_plans\roleplay_adviser.json --heartbeat 120 --live`.
The plan (game s): 600 add Fremen until 1800, 900 new expiry 2400, 1200 remove, 1500 remove of the scenario rule (refused by
the sidecar), 1800 add with `baseRevision` one behind and 2100 add of an unknown victim (both `force`d past the sidecar so the
game's own refusal shows). Expect: `gack` accepted x3 (kind rules), `gack` rejected why `stale` x1 and `rule` x1; `rpon` for
Fremen with `src` adv once (and again or not at the new expiry, per roleplay.py), `rpoff` for it at the removal, `rpblk` for
Atreides->Fremen only between g600 and g1200 (it may be absent: an `inconclusive` pair, not a failure), the scenario
rule's `rpon` src scn untouched and no `rpoff` for Harkonnen. Sidecar ledger (`work/steer/Atreides-scripted-*.ledger.jsonl`):
three `ok` rules entries, one `rule` (scenario refusal), then `game:stale` and `game:rule`; the report prints
`forced_rule_edits` 2. The scenario's own ban is always listed in the digest (`--digest-log`) as `src` scn.

## Task board arbitration row (`tpick`)

`AIMOD {e : tpick, f, k, tgt, sc, inb, F, U, n, top, topk, topsc}`, written by `rules/board.py` `_portfolio` once per
target per `TPICK_T` 20 s at every launch decision that asks the board (hunt start, raid, vanilla siege, Defense; not the
base-kill leader). `k` / `tgt` / `sc` are the launching rule's pick and its board score (gain / (T + 30)); `top` /
`topk` / `topsc` the best live board entry of the faction (the board's pick; `top` = `tgt` when the rule picked it).
`F` is the value of the faction's armies no claim at `SIEGE_P` or above holds, `U` the armies' value the `n` live entries
scoring above `sc` need, and `inb` indicates whether `U` plus this launch's A fits `F`. The portfolio only logs.
A different top pick shows disagreement. `inb=false` describes a budget estimate. Neither proves
lost value. Link the candidate to actual orders by session, faction, target, action and time. Check
overlapping army IDs, feasibility and deadlines before treating a successful task as expendable.
Compare outcomes for both objectives, including cases where both succeeded.

## Siege launch forecast row (`sfc`, rules/siege.py gate 1d)

The vanilla gate for another faction's village logs at most one `sfc` per faction per 10 game seconds.
It skips neutral targets and main bases. Fields are faction, siege kind, target, `fc` (ratio × 100),
`ours` and `theirs`. The null-unit forecast uses a walk allowance plus action duration, including the
Atreides liberation adjustment. See `SIEGE_*` in `rules/siege.py`. A refusal can appear as `space` with
reason `fc`. Logging is throttled and the final force has yet to be picked.

For enemy-village results, filter the launch target by kind and owner before joining ends by session,
faction and order ID. The aggregate scorecard groups by action and includes neutral targets.
Separate unmatched or unfinished orders. Report attempts, successes per game hour, completion among
ended orders, retained territory and losses. Compare predicted power with participants at first contact.
A quiet log cannot establish whether a candidate passed.

Live check of the shared window (siege-join): a `join` row on an owned village carries `win` 280 (Pillage 160,
Atreides Liberate ~298), not 90. Expect `sact` `M` >= the gate's `theirs` in most owned-village launches (was below
it in 24 of 34 failed Liberates), enemy-village Liberate success above 28/198, and fewer strat `weak` drops of
Liberate. Neutral targets still log `win` 90.

## Operation zone row (`opz`, always on)

`AIMOD {e : opz, f, a, op, left, hp, rpm, eta, gain, ex, d, zx, zy, ch}`, written by `rules/opzone.py` (tick chain after leash,
every `OPZ_T` 2 s per faction). An army of ours under Toxic Vapors (`TToxicVapors_Armies` on it) or in a zone with
`OrbitalStrike`. `op` the zone trait, `left` seconds until the zone application ends (`getAppEndTime` - now; `OPZ_OP_T` 90 when
none), `hp` life %, `rpm` life % lost per minute used (data rate or the larger observed one), `eta` seconds until its capture
completes (-1 not occupying, -2 no progress sample yet, 1048576 frozen), `gain` life % saved by walking out against staying,
`ex` the walk out in s, `d` its length, `zx` / `zy` the zone centre. `ch`: `go` (left its order and Moved to the nearest
operation-free neighbour zone's centre), `fail` (the Move was refused), `stay` (the gain is under `OPZ_GAIN` 10%), `siege` (the
capture completes first), `wait` (first sample of an occupying army), `nodest`, or an owner that keeps the army: `rot`, `worm`,
`strike`, `camp`. `go` / `fail` always log, the rest once per army per 6 s. Live check: a Harkonnen (vanilla or human) Toxic
Vapors or a Corrino Orbital Strike on a zone holding armies of an AI faction; the `go` rows' `hp` against the same army's later
rows (`hp` after the walk), `left` against the cast time + 90 s, `rpm` against the data rate (`OPZ_ORB_RATE` is a guess).

### Natural Toxic Vapors casts (`opsbrain/vapors.py`)

`AIMOD {e : opcast, op: MToxicVapors, f, why, zs, zid, s, L, Lo, n[, d]}`: `why` defend (a village of ours under siege / capture, `s` it) or
siege (a Military order's target `s`, `d` = its nearest army's distance), `L` expected life removed from visible enemy armies in power,
`Lo` the same for our / allied / neutral armies there, `n` enemy armies counted. A refused cast is the usual `opfail`. Live check: a
Harkonnen match with ISpaceGuild level 2 (`ophold` `inf`) holding `MToxicVapors`; each cast should show `L >= VAP_MIN_L`, an `opz` row
of an enemy army within a few seconds (`left` ~ 90) and its life falling ~1% / s while it stands.

### Forcing a cast (`opTest`, scenario `opzone`)

Natural matches rarely put a vapors zone on an AI army. `"opTest": {"every": s, "max": n, "op": "TToxicVapors"}` builds
`aimod_optest` (`tools/rules/optest.py`; the key reaches the boot build like `wormTest`: `patch_boots` records it as `opTest`, so
switching scenarios re-patches; without it nothing is emitted). Every 1 s per faction, at most once per `every` game s over all
factions and `max` times per match: the first army (not a harvester) standing in a zone that does not carry the trait gets it applied
exactly like the ability (`TraitsManager.apply` on the zone, `Ability(ToxicVapors)` source, temporary `OPZ_OP_T` 90 s, no caster
faction; REVERSING "Zone trait applications"). Only `TToxicVapors` is offered. Row `AIMOD {e : optest, f, a, zx, zy, op, ok}`: `ok` 1 =
the engine returned an Application, 0 = it refused. A mechanical-only army takes no `TToxicVapors_Armies`, so its cast gets no `opz`
row (the report then says INCONCLUSIVE; run again).

`mod check-opzone` runs `testbed on opzone`, a 10-minute match and the strict log checks, then lists each cast with the first `opz`
row of the same army within 30 game s (`ch`, `left`, `hp`, `gain`, `ex`) and the go / stay counts of all `opz` rows. Exit 0 when every
cast was applied and decided on, 3 otherwise. Check by hand: `left` ~ 90 on the first row (confirms the seconds unit), `hp` of the
`go` army after the walk, `stay` rows only when `gain` is under `OPZ_GAIN`.

## Base-kill rotation row (`rot`, rotation always on)

`AIMOD {e : rot, f, act, a, hp, hp0, d, age, why, ph, k}`, written by `rules/rotate.py` from the fight retreat wrapper and
`rules/micro.py`. A rotating army walks to our nearest safe structure (`strand._nearest_home`) and the rotation is its only
commander until release: every micro site (Attack, Reposition, Flee) skips its command. `act`: `out` (a wave army of the
current go inside `ROT_R` 100 of the base, life under `ROT_LIFE` 40%, leaves; `hp`/`hp0` life when it left, `d` distance),
`safe` (alive beyond `ROT_SAFE_D` 100), `back` (released at `ROT_BACK` 70% life, `why life`, or after `ROT_CAP` 150 s,
`why cap`), `in` (inside 100 of the base again), `end` (still alive, outside, when the `ROT_TRACK_T` tracking ended), `dead`
(`ph` the phase it died in: 0 walking out, 1 out, 2 after release), `hold` (`k` attack / reposition / flee: a micro command
skipped for a rotating army, per army per 10 s). `age` is the seconds since `out`; `hp - hp0` is the health regained.
Judge survival (`end` / `in` instead of `dead`), health regained and useful return (`in` / `end` with `hp` at or above 70%)
per exit, whatever radius it crossed. Match each exit to the same army and campaign attempt. Report the numbers
reaching safety, returning, dying and remaining unobserved, with the available follow-up time.
Compare damage retained and replacement losses across similar waves. A single exit rate from one
match cannot establish that rotation helps.

### Economic forecast row `econ`

`efc.py` logs faction, free CP and stock, net rate per game day and days of cover every 30 game
seconds. Resource keys are `sol`, `mp`, `pc`, `fc`, `au` and `inf`. For example, `soln` is the net
rate and `dsol` the cover. **99 is a cap.** It can mean nonnegative flow or at least 99 days of stock
at a negative rate. Read the net field too. Solari also carries `sres` (what the vanilla AI has reserved
for buildings, units, abilities and orders; 0 for a human), `sfr` (`sol` - `sres`, negative = overcommitted) and `dsolf`
(cover of `sfr`). Spends with no earlier commitment (CHOAM shares, gear, operation casts, trades) are not
forecast: REVERSING "Solari spenders".

### CHOAM market row `choam`

`rules/choam.py` reads the market every 5 game seconds once it is open (game day 30) and writes one row per living
faction when its shares change (`why` buy / sell), the total changes (`gen`: a spice report adds shares, or a
defeat), the refusal for a 20-share buy changes (`chk`), the faction is first seen (`seed`) or 90 s passed
(`beat`). Fields: `sh` shares, `bp` ratio in basis points (shares / `tot`), `tot` total, `open` pool, `mh` Minor Houses,
`qb` / `qs` buy / sell quote per share x 100, `cd` buy cooldown left (game s), `can` refusal reason of a 20-share buy
now (`EReason` index in `tools/ereason.json`; 1 = Success), `sol` / `sres` / `soln` Solari stock, reserved, net per day,
`need` shares still to buy for more than half of the diluted total, `eta` days to that (99 = none in sight), `lim`
what bounds it (`money`, `cd`, `pool`, `win`, `now`). The estimate is capability, not intent (vanilla buys only
from a Solari surplus and never aims at 50%): compare `eta` with the shares actually bought. Maps for rules:
`chfin` (faction -> days), `chlim` (faction -> limiter). Live check: no `choam` row before game day 30; a `seed`
row per faction at the opening; `buy` rows when an AI buys (20 shares each, `sh` +20, `qb` up ~3% after,
`cd` ~15 s right after); a `gen` row at each spice report (`tot` +2-8%, every 25 days); `can` 1 for an AI with
Solari and no cooldown, `CHOAMCooldown` / `MissingResource` / `NotEnoughSharesToBuy` indexes otherwise; `eta` of
the share leader falling over a match while `lim` names the real bottleneck. Zero `trap` rows from `rules/choam.py`.
Live check of the stake purchase (`chbuy`, LOG-CONTRACT): a Corrino / Harkonnen / Smugglers AI (not VANILLA_FACTIONS, not the
human) logs `build` rows with `n` 5, `sh1` = `sh` + 5, `cost` ~ 5 x `qb` (+ impact) once the market is open and `free` covers
the lot + 400 + 3 days of any deficit; the following `choam` row says `why` buy with `sh` +5; `bp` climbs to `tgt%` (30) and then
the purchases stop; after a `gen` row dilutes it below the target, `keep` rows resume. A starved faction shows `budget`
(at most one row per 60 s), a closed window `refused` with `can` = `CHOAMCooldown` / `NotEnoughSharesToBuy`. Vanilla's own
20-share buys of that faction keep appearing as `choam` `buy` rows without a `chbuy` row. A faction whose `bkrt` route is `choam`
aims at 45 (`tgt%` 45, `m` route, ceiling 450). Bid: once such a faction's own `choam` `eta` is within 6 days (`bkrt` choam
needed), `chbuy` rows say `m` bid, `tgt%` 50 and keep buying past the 45 until `bp1` > 5000 (testbed blocks the actual win:
the row shows the share above 50); `livecheck` prints `chbuy:` with the top share per faction. Price ceiling: no row with `n` > 0
has `px` above its `ceil` (livecheck prints `LOTS ABOVE CEILING` otherwise); a lot above it logs `why` price with `n` 0 and
the Solari stock is unchanged. No row from a human or a VANILLA_FACTIONS faction; zero `trap` rows.
Live check line (`_live_choam`): `choam:` last share ratio, `eta` and `lim` per faction with `sfr` / `dsolf` from the last `econ` row; `choam: NO row` when the match passed game day 30 without one.

For Harkonnen compare village count `nv`, active Oppression `vo`, aftermath `ve`, `opick` eligibility
and actual successful casts. Measure net income over the full effect and aftermath, rebellions per
cast and missed production. Use matched game-time horizons and verify the actual starting stocks.

### Council rows `cnf` `cnr` `cnv` `cnest` `cnobj` `cnact` (rules/council.py, always on; steering rows `cnobj` / `cnact` below)

`cnf` (one per living faction), `cnr` (one per resolution) and `cnv` (one per faction and resolution that cast votes) are

Leader ballot (rules/councillead.py, unrun): `cnact` act `lead` rows per trailing faction and council, in any match where a leader is public (`bkl`, and `bkrv` in a race) and the agenda lists `ArchitecturalSurveys`, `VehicleRegulation`, `SaleIncentive`, `ControlledMarkets` (Malus) or `ImperialPropaganda`, `InfrastructureValidations`, `TaxNegociations`, `CHOAMNegotiations`, `TroopInventories`, `MilitaryService`, `SpacingGuildRessources` (Bonus). A `normal` scenario match reaches it (144005 listed 12 of these in 12 councils). Check: `want` > 0 with `res` 1 from a faction whose `cnf` `inf` sat near its `cap` (153731: all 12 rows said `want` 0 because `lv` was ~0 before the first `cut`; now `lv` after it); the leader's `cnr` row (`wk`, `own`); no `cnact` `lead` row for the leader itself or for a faction with a `cnobj` objective; `cnpay` `pi` equal to the Influence the `lead` ballots cost beyond the free votes.
written when a council's votes close (the wrapper of `LandsraadManager.closeVotes`: `cnf` before the Influence is paid,
`cnr` / `cnv` after the count); `cnest` is the per-faction Governor finish estimate, written on a change of its limit,
at the first sighting and every 300 s. Fields: docs/LOG-CONTRACT.md "Council rows". The first council opens at g 600
and then every 600 game s; the game clock is paused inside it, so its rows share one `g`. Live check, in a match of
at least 25 game minutes (2 councils): `cnf` shows `us` = floor(`cv` + `inf`) for each faction (the engine's own usable
votes; no row may show `us` below `cv`), `pl` <= `us`, a Fremen `acc` false and `cv` 0, a Smugglers `cv` 0 until 5k
hegemony then 50, an Ecaz-free-vote case `cnv` `fr` 30 on every resolution for Ecaz after its 10k; `pi` > 0 only for
a faction whose `pl` exceeds its `cv`, and its Influence the next day falls by about `pi` (compare `snap` rows). `cnr`
`v0` >= `v1`, `wi` 0 with a faction kind in `wk` for the Governor proposal, `own` equal to that kind after it passes
and `grem%` about 3000 (30 days x 100) right after a fresh election, unchanged `grem%` countdown when the sitting
governor is re-elected, a new count after another faction wins. `cnest` `lim` `hold` for the sitting governor with
`d%` equal to `grem%`, `inel` for a faction below Standing 450 or owning no other charter (a Fremen: the region and
sietch conditions), `charter` / `next` for an eligible one with `sc` the Governor charter's score (50 = chosen at the
next council: `ch` = DuneGovernor). Maps for rules: `cnfin` (faction -> days to its earliest Governor win), `cnlim`
(faction -> limiter); `rules.councilobj.gov_finish` loads one. Zero `trap` rows from `rules/council.py`. Unverified until
run: that `EnumField` of the winning choice reads (`wi` / `wk` null means the cast of the Dyn to `EResolutionChoice`
failed), and that the `closeVotes` call site was found (the build refuses to build otherwise).
Live check lines (`_live_council`): `council:` councils seen, per resolution the winner and the votes, the Governor holder and `grem%`, `cnest` `lim` per faction, and the `us` = floor(`cv` + `inf`) mismatch count.
War chest live check (killplan, a member of the plan not yet at war with the leader): `pdec` why bk r MissingResources then a `dwar` bk 1 within a few game days instead of 1000+ s; `res` on that member's `pdec` rows = the quote (~52); `cnact` act `trim` with `obj` none at a council, `cnf` `pi` 0 for it; its `econ` `inf` climbing between councils. Stall clock: a Liberate of a leader village that meets an army en route no longer ends `stop src AIOrders.checkRegroupOrder` ph 3 within 10 s of a micro `Attack`; its `phase` rows reach 5 or the order ends by a unit death / peace.

**Steering live check (`cnobj`, `cnact`; needs 25+ game minutes, a faction whose route is `gov`: a `vplan` row with `sr` gov).**
`cnobj` per AI faction on a change: `obj` `pursue` only with `vplan` plan lead / accelerate, `sr` gov and `cnest` `el` 1;
`deny` only with `vplan` plan deny and the leader's route gov; none for a human or a `VANILLA_FACTIONS` faction. `rsv` =
the usable votes (`cnf` `us`) of the side to beat (deny: the leader; pursue / hold: the sum of the `deny` factions) less `cv`, plus 10 per click still needed, at most `inf`. A council whose agenda lacks the objective's resolution (`cnr` has no DuneGovernor / LossOfRights): the faction's `cnact` act `trim` row (`n` Influence still paid <= `inf` - `want`) and `cnf` `inf` - `pi` >= `rsv` (govlead council 1: nobody burns its ~1200 Influence on other resolutions). While `pursue` and `cnest` `ch` is not DuneGovernor: `cnact` act
`invest`, `res` 1, `n` (score) rising by about the days left, `inf2` = `inf` - 10, until `sc` >= `tg` (50, or the best other
charter's `cs` + 1 when that is higher); the next council's agenda then holds DuneGovernor (`cnr` r DuneGovernor). Rival
case (needs another eligible charter with an invested score; seen as `cnest` `cs` >= 50 and `ch` another charter while a
faction is `pursue`): `cnobj` carries `cs` and `tg` > 50; Influence >= the clicks to `tg`: invest rows continue until `ch` =
DuneGovernor; Influence short: `cnobj` obj `pursue/wait`, no `cnact` invest, `rsv` 0, and the agenda then holds the rival
charter (`cnr` r = the rival), not DuneGovernor. A match with no Governor-route faction cannot exercise it. Before each council's close: `cnact` act `vote` rows with `n` = `want`, `res` 1: for `hold` / `dilute` the
usable votes in steps of 10 (`cnf` `us`, floored to 10), and `cnv` showing the same votes on that resolution only; for `pursue` on the Governor vote (from 2026-12-18, govlead `012646`: all-in left 210 at the next council and LossOfRights passed 343-335) the opposition's reach (open votes + `_pending` + 9 + CN_PURSUE_MARGIN) in steps of 10 (`fl` `size`), or only the free votes when the reach exceeds every vote we can take (`fl` `wait`, from govlead `033747`); vanilla's larger ballot is replaced, so `cnf` `inf` - `pi` after the count keeps the stock above the reach for the `hold` ballot; for `deny` the margin only (`cap` = every vote the engine takes
= the old `want`; `ld` the leader's bound = the votes on its choice at that moment + its `getFactionVotesLeft` while it has not
committed and has no ballot on the resolution (CN_TENT_MARGIN once it has); `sd` the votes already on our choice; `want` = (`ld` + 1 - `sd`) up to 10, 0 when `sd` > `ld`, at most `cap`).
**Deny split live check (govlead, `20261217-031317` was the failing run: three deniers voted 600 + 1080 + 1200 against a
leader's 1400, then 240 + 230 + 280 against 110).** Per council with 2+ `deny` factions and a leader on the ballot: in the
order of the `cnact` rows each uncommitted denier's `want` is about its Influence-stock share of the missing votes (`nd` = the deniers still to come), the last one (`nd` 0) covers the remainder and shows `va` > 0 when it afforded the uncommitted vanilla voters' votes left (`va` > 0 with no extra votes means it fell back); a denier whose `sd` already covers `ld` has `want` 0; the deny
side's `cnv` votes in total are within ~1.3x of the leader's `cnv` votes, the leader still loses
(`cnr` `wi` / `wk` not the leader; `v0` > `v1`) and the deniers' `cnf` `inf` - `pi` after the close is higher than the old
run's (Influence left over, not 21-180 at the next council). A faction whose `want` is `cap` with `sd` + `cap` <= `ld` cannot
cover the margin alone: a later denier's row then shows the shortfall in `want` (`sd` = what the first put there). From 2026-12-18 the public pool counts (`pl` of the factions at war with the leader that have not voted): when `cap` + `pl` covers the ask, each denier pays an equal share (`fl` `pool`, `want` ~ ask / (`nd` + 1)) and the later rows' `sd` grows to cover it; only when the caps together fall short is it the free-only row (`fl` `free`). **Block timing (govlead):** `cnact` `block` rows start while the Governor charter's score is still under 50 (the pursuer's `invest` clicks g271-g481 in `012646`), `cap` >= `want` - `cs` + 1 on each. A loss while
the totals were enough points at the compile factors (attributes 1104 / 1105 scale a vote when the choice is another faction's)
or the leader casting more than `getFactionVotesLeft` (free votes);
`deny` against a sitting governor: `cnr` r LossOfRights with `wk` true. `res` 0 means the engine took fewer votes than asked
(read `n` against `want`). Unverified until run: that the `placeVotes` call site was found (the build refuses otherwise), that
vanilla places its ballot only once per Votes phase (repeated calls make repeated `cnact` rows with the same `n`), the cost of
a click (attributes 833 / 834), and whether the contest-sized reserve is enough to win.
**Reserve readers live check.** While a faction's `cnobj` is not none (`pdec` `res` = its reserve): a `pdec` act wait why
`reserve` (or act blocked why `order`) on a dmz / guard / order war when `inf` - 50 < `res`, no `dwar` for that war until
`inf` >= `res` + 50 or the reserve ends; a `pdec` act war why `bk` is never held back. No `pagate` / peaceful Annex use
below PANNEX_INF + `res`. Then the next council's `cnf` `us` and `cnact` `vote` `n` reach `want` (`res` 1) where the earlier
council fell short. A `pdec` row with `res` > 0 and act war why dmz / guard means the war was affordable.

### Research request row `rsteer` (rules/research.py, always on)

One row per change of a faction's research pick, requests or reason, not per pick call: `f`, `why` (`none`, `tree` no
source in the faction's tree, `have` the effect is already researched, `nospeed` Knowledge speed 0, `late` the chain
misses every deadline, `pick` the score was raised), `pick` (development id, `-` none), `req` (mask of the owners the
pick serves: 1 campaign), `n` unresearched chain items left, `eta` the chain time in days, `dl` days to the deadline (0:
none). Scenario: force a level-2 campaign (the two-boost leader scenario of "Measuring") and read the first `rsteer` of
the faction: `pick SupportStructures req 1 n 4` for a faction with no progress, then the chain researched in `n` steps
with no second row. Every faction posts the `grow` request from its first pick (no plan needed): `req 2` (bit 2), `pick LocalDialectStudies`
then `LayoftheLand` (none for Fremen / Corrino) then `OutpostLogistics` (Atreides `EmbraceCulture`); a capped army (`snap` `cpf` < 5)
posts `cap` (bit 16): `pick CalltoArms` (its faction row) then `HighCommand`; `passive` is bit 4. Row `afocus` (f, st set / drop, why heg / score / late / gone / swap, sl
the vhc slot and lt its landing game time on heg / late, tx the next payable tax game time, tgt village uid, sc its score) at each change of the faction's own Annex focus, next to its `gfx` rows (`boost`, `wait`, `holdend`, `done`; `done` counts only a focus still held when the village turns ours; the focus is kept while our own launch on it is under AFOC_TTL old):
one `set` per race, `wait` rows with a falling `qty` while Authority is short, `drop` only when the village stopped being
a candidate, `done` once it is ours. Step 6 checks: a faction whose `vplan` plan is lead / accelerate with route heg gets a focus (a disrupt / intervene faction has none by design); a `why score` focus followed by `drop why swap` + `set why heg` once a counted village (`vheg` c1-c3 with w1-w3 = its Hegemony, 1600 in a special region) appears; `lt` at most `tx` on a `why heg` row when a tax is payable; `afocus` set / drop counts per faction stay in single digits per match and no `drop late` is followed by a `set` of the same tgt; `gfx holdend` only after 300 s with no `wait` qty shrinking. A deadline that the chain misses reads `late` and vanilla picks. Atreides read `tree`. Check that a
capture waiting on Authority (`gfx st wait`) does not delay the chain (research starts the same alert pass).
Row `rdev` (rules/research.py `build_research_start` / `build_research_done`, observer, every faction, vanilla ones too) = the engine's own
research: wrappers of `Developments.doStartResearch` and `doAcquireDevelopment` (all grant paths). `act start`: `f`, `dev`, `q` queue
items left, `pk` / `req` the faction's last `rsteer` pick id (`-`: vanilla's own choice, null: no pick seen) and owner mask it served,
`cost` the Knowledge it needs now, `dur` its days at today's net speed (x100 in the log field `dur`); `act done`: same plus `st` the faction's
total researched steps x100 (the S of the cost formula). Read: the chain of a pick is done when its target's `done` row is logged;
the gap from the last `done` with `q 0` to the next `start` is the idle time (vanilla re-picks only on the next DevelopmentWaiting
alert); `cost` / `dur` give the speed and a forecast for the `rsteer` `eta` check; `snap` carries `kn` (Knowledge, the speed base). There
is no `cancel` row: the AI never cancels (the queue is only drained), a human cancel / blackout is outside the question. First useful
use of a requested effect is not logged here: join the `done` row of the effect's development with the first later Annex capture
(route) or main-base damage (campaign) row of the same faction. Row `rdem` (rules/econ.py `build_rdem`, observer): vanilla's replace path demolished a building after a r 157 refusal: `f`, `s` village, `k` the demolished kind and `sc` its vanilla score x100, `pk` the pick and `ps` its score x100, `sl` the village's empty outpost slots before the call (-1 unknown). One row per demolition; join `bstall` r 157 / `bstart` on `s` to see whether the pick was then built, and `ps` - `sc` for the gain. Row `bstart` (rules/econ.py `build_build_start`, observer): a construction really began Row `mdead` (rules/mainrank.py `main-rank`): a `Main_*` pair dropped as NaN, `why` `space` (every district NotEnoughSpace) or `use` (benefit not usable now); read it with `bres` r 77 on a `Main_*` pick (should be none) and `bstart` of Main_RecruitCenter / Main_MilitaryAcademy against `snap` `cpf`.
(`Upgrades.doAddUpgrade`; `bres` logs only refusals): `f`, `s` structure, `k` building id, `d` district slot. Row `bdone` (rules/econ.py `build_build_done`): the building became active (`BaseBuilding.onFinishConstruction`, called only when
a building leaves status 3 / -1 into working): `f`, `s`, `k`; a `bstart` with no `bdone` on the same (s, k) is still building or finished
into a status that is not working. `rdev` act `cut` (rules/research.py): a rival's patent cancelled the faction's research (`hit` 1,
`prog` the progress lost x100) or removed it from the queue (`hit` 2); `by` the patenting faction. tools/econjoin.py joins all of them.
Live check line (`_live_misc_rows`): `research steering:` rsteer count by `why` and `pick`; the same function prints `cease fire:` (`cfire` by choice / why) and `toxic vapors:` (`opcast` op MToxicVapors per faction).

## Benchmark (normal-resource and late-game, several seeds, rotated seating, revision vs revision)

> **Never benchmark against vanilla AI to judge AI quality.** Evaluate play from first-principles Dune: Spice Wars
> mechanics (`work/data.effective.cdb`) and optimal play across matched live runs. `VANILLA_FACTIONS` (`--vanilla` /
> `mixed` / `focal`) exists only to verify mixed-play isolation and compatibility, not as a quality bar.

Use `tools/bench.py` for the matrix and paired summaries. `tools/benchmetrics.py LOG` reports a single match.
The templates are `bench-normal`, `bench-late` and `bench-late-adv`. Each prep writes the same generated
`bench_run.json`. Serialize runs on this installation. Keep boosted campaigns separate from ordinary starts.

| Scenario | Start | Game min | Real min per run (+4 overhead) |
|---|---|---|---|
| `bench-normal` | The game's `faction.startResources` (Solari 1000, Plascrete 500, Manpower 160, Authority 60; Influence 50 except Fremen, who have none) plus the Insane bonus of `faction.startResourcesByDifficulty` (+1000 Solari, +400 Plascrete in data.original.cdb; additive: `Player.finalize` adds the AI's difficulty entry on top of `startResources`, only for a player that is AI at that moment, so the human slot gets none; checked in 134810 where the three AI seats started at launch Solari + 1000 and the slot at launch; `tools/pilotcheck.py` expects it), start units only, no developments, no forced wars, no L | 90 | 19.6 |
| `bench-late` | Same start, a long match: expansion is over (about 51 villages for four factions, 4 neutral left at 92 min in a boosted match) and the base-kill phases are reachable unboosted. Optional per-run `late_boost_min` presses late.json's L (hegemony only) | 150 | 32.6 |
| `bench-enabled` | `bench-normal`'s start with `allowVictories` Hegemony, Political and Economy: a match ends at the first real victory (`win` row `blk` 0) or at the time cap; a game with no victory is censored, never a win. `bench.py new NAME --tier enabled` | 90 (a cap) | 19.6 |
| `bench-late-adv` | Advanced start by equal stockpile and armies (fast.json's), no grants, no wars, no L. Boosted on purpose: compare only with itself | 90 | 19.6 |

Compare runs at a common game time. By default the report rounds the shortest finished run down to
five minutes. Set `--horizon` explicitly when comparing revisions and check that every run covers it.
The 130-cell testbed differs from a standard skirmish. Non-slot AI uses Insane and the slot reads
Medium after `ai true`. Hegemony, political and economic victory are enabled in `bench-enabled` and disabled
in the other benchmark templates. Keep data pack, game build,
speed and rendering settings identical across arms.

**Controls.** Seed: `seed N` in the O macro (`bench.py` writes it per run). It fixes the geography and village layout, not combat or AI
randomness: `bench.py new --reps 2` runs a setup twice and `report` prints the repeat spread. Seating: the faction list is rotated left by
`rotation` (0-3) and `humanSlot` stays 1, so the faction at index 1 is the slot faction (its AI reads Medium after `ai true`; `report` drops it unless `--include-slot`). The other factions' bases sat in the same place in archives with `humanSlot` 0 and 1, but whether the order of `factions`
moves bases is unverified: each run records `seat` (first army of each AI faction at g < 2) in the matrix, and the first rotated pilot run
answers it. If the bases stay put, rotation still rotates the slot, the vanilla arm (`vanilla_idx` 0) and the L target, and the seed is the only
geography control; the closest substitute is more seeds. Arm `base` runs the mod on every faction; arm `mixed` (`--vanilla`) adds `VANILLA_FACTIONS` on list index 0 for the in-match A/B (`report --ctrl`: that faction against the
same faction, same seed, on our AI in the other rotations). The archive's boot record is checked against the arm's `VANILLA_FACTIONS` at `finish`. One matrix is one build: to compare two builds, run the same matrix at two git revisions and read both reports.

**Outcomes and arms** (tools/matchoutcome.py; `bench.py finish` stores one per run, `status` / `report` count them per arm)

- Category from the `win` row only: `win` (`blk` 0, known winner: 1 for the winner, 0 for each rival), `milestone` (`blk` 1: a blocked condition, the review is cut at that row and nobody gets a reward), `censored` (`timeout`, `missing_hook`, `truncated`, `unknown_winner`, `unknown_stop`: null for everybody). `benchmetrics` `alive` / `place` / `top` / `won` / `winner_inferred` are snapshot diagnostics; `win` is the verified result (`win` None = no reward).
- `mod testbed on` stores the resolved scenario, revision and dirty state, pack and boot hashes in state.json (`launch`); `mod match` adds the stop reason and time cap; `mod log` binds both to the archive's `.meta.json` only when the installed boots still match and the log was written inside the recorded match. Older archives have no `launch`: their scenario, controls and stop reason are unknown. `bench.py finish` compares the bound launch with what the run asked for (`LAUNCH DIFFERS`).
- Engine-enabled routes come from the launch scenario (`allowVictories` over the `allFactionsNewGame` blocked array); `vplan.en` is only what the planner considered, and reads 7 in a fully blocked game.
- Arms: `base` (all four on the mod; same revision in every seat gives 25% wins by construction, so it studies interaction and balance, not strength), `mixed` (`--vanilla`: list index 0 on vanilla), `focal` (`--focal`: one mod seat, the human slot, against three vanilla seats; rotate the factions through the slot; the slot's AI reads Medium after `ai true` against Insane vanilla, a handicap every focal result carries; `report` keeps the slot seat for this arm). `--game-min N` sets the time cap in game minutes per run.
- `python tools/matchoutcome.py LOG... [--tally] [--json]` classifies archives (identical ones by SHA-256 counted once) and counts categories, censor reasons and damage flags (trap, rule_failure, gap, ambiguous_controls, bad_build, partial, unusable_rows) per revision.

**Running a comparison**

From `ai-mod/`, using the project Python, replace `NAME` with a fresh matrix name.

1. `tools/bench.py new NAME --tier pilot --vanilla` creates both `base` and `mixed`. Without
   `--vanilla` a new matrix contains only the base arm. Use `--interleave` when alternating arms.
2. `tools/bench.py plan NAME --limit 2` previews the first two pending runs. Adding `--run`
   executes them. Check which arms ran, initial stocks, seats and archive switch metadata.
3. `tools/bench.py status NAME` shows remaining work. `tools/bench.py report NAME --a base --b mixed`
   compares lineups. `--ctrl` compares the same faction under mod and vanilla control across mixed
   rotations. Other factions influence one another and the data pack is global.
4. For a behavior change, use separate identically configured matrices at the two revisions. Match
   by scenario, seed, rotation, faction and horizon. Record revision and boot hashes. The pilot has
   one seed, `standard` three and `late` two. Check repeated runs before generalizing.

**Metrics per faction per match** (`benchmetrics.py`)

- `alive` estimates activity from a final `snap` within 90 game seconds of the latest faction snapshot.
  `won` flags a sole inferred survivor. `place` ranks villages held with structure and army tie-breakers.
  `top` marks a living faction ranked first. Missing telemetry can mimic elimination. These fields
  cannot establish a game's victory condition or a competitive win rate.
- Territory. Villages held at 10/20/30/45/60/90/120 min, at the end, peak, village-minutes, gained, lost, lost to an enemy, retention = end / peak. Read from
  every row that carries a village entity with its owner `o`; `lost` counts a change from f
  to anyone, `lost to an enemy` only to another faction. Gained matches the Annex `Success` count for Fremen, Harkonnen and Smugglers.
- Economy. `soln`, the net Solari the game reports per game day (30 game s: consecutive `snap` stock deltas are about one `soln`), mean from 5 min,
  mean of the last 6 days, least-squares slope per game hour, values at the checkpoints; structures (all buildings) and army cap `cp`.
- Casualties. `odead` counts removals as dead on orders. Off-order deaths can be missing. `odead` fields: `f`, `a` (army, with position), `tgt`, `hp` (0 = dead), `lr` (life ratio at the army's last sample in a fight, rules/heal/retreat.py map `alr`; x100, -100 = never sampled; the real life before the death), `ph`, `n` (armies in the order), `oid` (the order), `kl` (killer: first opponent in the victim's `combatInfos`, entity with kind / owner / position; null when none left), `ci` (opponents listed), `db` (distance to the owner's nearest active main base, 1073741824 = none). Changes in order use or direct commands can change coverage differently between arms. Compare observed
  losses, end strength and worm deaths separately. Do not equate absence from a wave with death.
- Neutral fights (fight retreat `neutral`). Live check: `retreat` rows with `act` `neutral` (fields `en` / `my` = neutral / our power in the fight, `adj` 0) for armies fighting Militia / Rebels / Renegades, ours <= 0.65 x theirs; `odead` `lr` of Resupply-order deaths (a retreat that works shows them leaving at 30-60%, not ~5%) and Resupply-order deaths per faction against 6.5-8.9% of Resupply orders. `en` stays 0 in every row when neutral Militia are not in `State.armies` (then the gate is inert: check this first).
- Objectives. Compare siege launches, ends, cancellations, successes and open orders. Completion is
  successes divided by ended orders. `siege_base_kills` counts successful non-village Raze order ends.
  Direct campaign commands can bypass that signal. Verify base life, recovery and elimination
  independently before reporting a kill.
- Responsiveness. Threat: another faction's Military siege order on a village we own (orders on one village under 120 s apart = one). Response: our
  first `Defense` or Military ArmyFight order whose target lies within 300 of the village, or our first `fight` row within 300, from 60 s before to 600 s
  after. Latency = response - threat (0 if already there); unanswered counts as 600 in the median and in the unanswered share; a threat with no response
  and under 600 s left is dropped. No opportunity row exists for a vanilla faction (`acand` and `strat` are ours), so opportunities are not measured.

**Aggregation.** Pairs are (scenario, seed, rotation, faction) for arm B against arm A (`--ctrl`: (scenario, seed, faction), vanilla against our AI). Per metric: pairs,
both means, mean difference, 95% bootstrap interval, sign-flip p (exact up to 14 pairs), pairs needed for 80% power. Verdict `noise` = the interval holds 0
and p >= 0.1. Under five pairs there is no verdict. In a complete `standard` two-arm matrix, the
36 pooled faction pairs share 12 match pairs and three seeds. Factions in one match interact.
Treat the printed intervals as descriptive, inspect results by seed and match, and report repeat
spread. A noise verdict cannot establish equivalence.


## Check cost (offline check: unit suite, bcheck, lifecycle)

`tools/bcheck.py --scenario NAME` loads the same scenario overlay, AI switches and roleplay rules as the installer.
It checks the emitted AI functions. A live run still needs the installed patches and a Steam launch.

`python tools/namecheck.py [files]` is the 2-second check that loads no boot: it resolves every F405 name (ruff's star-import noise) against what the star imports really export and prints only names defined nowhere (a NameError at build time).

`python tools/check_test_policy.py` (<1 s, no boot) enforces the Testing Policy: blocks any new `test_*.py` importing `campaign_probe`, importing `rules.*`, or reading `tools/rules/*.py` source text.

A build is `boot.load` (crashlink parses ~13 MB of HashLink bytecode into ~1.1 GB of Python objects, ~8-12 s) plus `inject.apply` (~12-15 s) plus, for bcheck, the lint (~3 s). `boot.apply` (`testbed on`) adds `serialise` and a second parse of its output. Measured: bcheck of both boots 52 s (2 builds; `VANILLA_FACTIONS` its own process, 53 s), the suite ~80 s per boot, lifecycle 47 s.

A check does each unique piece once. Offline testing rules are fixed by README "Testing Policy" and enforced by `tools/check_test_policy.py`: do NOT add new `test_*.py` files for AI rules, strategies, heuristics, thresholds, or new emitted sections — `bcheck.py` and `namecheck.py` verify bytecode/section validity across both boots, and live matches (`mod.cmd match`) are the only judge of AI play. Existing `campaign_probe` tests are frozen allowlisted legacy/contract checks.
- The default build of the suite's boot is linted by `tools/test_bcheck.py` on `Probe.shared()` (the build every test module
  already shares). `bcheck.py` has no second build for it. `Probe` records `n0` / `n1` (the appended functions) and
  `built` (a copy of `FB.BUILT`: a later build rewrites the global), and builds with `FB.TRACK_SRC` because the baseline
  keys on rule source lines.
- `campaign_probe.pristine()` is the one unbuilt parse the three tests that build helpers on a vanilla image share
  (they add functions or restore what they change). It lives with the Probe builds in `_SHARED`, a failed parse cached too.
- The suite runs on `hlboot.dat` only. Which boot a test reads is not what it checks (frames of emitter builders, the
  fixture interpreter, log schema); the other boot is covered by its own `bcheck.py --boot hlbootdx.dat` build, which would
  fail on any id or name that does not resolve there. `AIMOD_TEST_BOOT=hlbootdx.dat` still runs the whole suite on it.
- `bcheck.py --boot hlboot.dat` under `AIMOD_SWITCHES` covers the gated sites on one boot (the gates are the same
  emitters on both).

`C:\ct\w\check3.sh` order: suite on hlboot (also the default lint), `bcheck.py --boot hlbootdx.dat`, bcheck under `VANILLA_FACTIONS` on hlboot, tools, lifecycle (5 parses: Probe default, Probe worm, pristine, dx build, vanilla build, plus lifecycle; about 170 s).

## Measuring

**Real-time cost of our code (`cost`, rules/cost.py).** The slideshow question: which of our sections costs real time. Each
measured entry point reads the app clock (`$Const.get_appTime`, the clock of every row's `t`) around its work and adds the
difference and a call count to two f64 globals of its own (no string, map or box per call); every 60 game s the tick wrapper
logs the slots called since the last row as `cost` `{k, a: [{s section, us total microseconds, n calls}]}` and zeroes them.
Sections: `vanilla.updateBlockers` (the vanilla call our tick wrapper rides on), `aware.scan`, `tick` (the whole chain),
one slot per chain rule (`hunt.build_hunt`, ... : one clock read between two rules), `obs.<event>` (an ai-log observer without
its vanilla call), `log` (the whole `aimod_log` row, Std.string + write + flush; inclusive of the rows' writers), `redir.<fn>`
(a rule wrapper vanilla calls through `_redirect`, inclusive of the vanilla function it wraps), `vanilla.<Class.fn>` (that vanilla call alone: `redir.X` less `vanilla.X` is our own time in the wrapper), `hook.<query>` (our `unsafe` / `threat*` / `own` queries, called from vanilla's sort closures and the chain, inclusive). Sections nest, so shares do not add up; `tick`, `vanilla.updateBlockers`,
`aware.scan` and the `obs.*` slots are disjoint. `mod log` prints the top sections by total ms with their share of real time
over the match and over its last third (`logfeedback.cost_summary`; `--json` key `cost`). Read it on a match that shows the
slowdown: `tick` + `obs.*` + `aware.scan` over the real time is what our code costs; the rest of the slowdown is vanilla or
the engine. `"switches": {"COST_LOG": false}` emits none of it (build unchanged). Cost of the measurement itself: two clock
reads per slot lap plus two f64 adds, about one clock read per rule per tick.

Before comparing runs, choose the outcome, time horizon and cost to monitor. Record health, missing
coverage and any configuration mismatch. Keep session boundaries and deduplicate repeated terminal
events. Trace individual failures on a fixed setup and assess improvements across matched seeds.

`vplan` is throttled by `VPLAN_LOG`. It records the faction, optional leader, plan and `why` (both the
response: none, lead, accelerate, intervene, disrupt, deny), leader and own routes (`rl`, `rs`), padded
ETAs in days (`el`, `es`), the leader's real finish (`elr`), assumed kill days (`kd`), rejection (`rej`),
resulting level (`lvl`, the projection of the response: intervene 2, disrupt 1, else 0), the need and
fallback (`need`, `fb`), `gap` (a denial nothing counters: `vote` while the council holds no deny objective, a CHOAM leader's `pool` / `cd` limit; `-` when handled). Live check: a CHOAM leader limited by `money` shows `why disrupt rl choam` and a war; a deny on a CHOAM leader shows `cnobj obj dilute` (own share under 25%) and a `cnact` vote on `CHOAMDilution` when it is on the agenda, `imm`
(leader finish within `IMMINENT_D` days), `en` (enabled-route mask 1 heg / 2 CHOAM / 4 governor), `rev`
(next review) and `soon` / `sd` (the nearest finish, with or without a leader). `bthreat` adds `d` (real
days) and `rt` (route). Compare against `bkill` level changes and actual actions. A logged `deny` or
`disrupt` alone does not demonstrate a counter.

`vheg` (per faction every 60 s, from the observation pass): `h`, `p%` passive hegemony per day, `tx` 1 when the next
spice tax is payable, `td` days to it, `tn` / `cn` taxes and captures landed by the finish, `cm` captures that land
after it (dropped), `c1`-`c3` their landing days, `fin` / `fin0` finish days with / without captures, `sv` the days the
captures save. Tax-plus-capture finish: `cn` 1+, `sv` > 0. Occupation too late: `cm` 1+ with `sv` 0 (the capture's
`c` is past `fin`). A correct tax read shows `td` falling to 0 at game time 1530, 2280, 3030, ... (every 750 s) and
the faction's Spice dropping then.

Live check lines (`_live_hegfinish`, `_live_afocus`): `hegemony finish:` rows, factions, `fin` / `fin0` min/med/max, rows with `cn` / `cm` / `sv` above 0, and rows with `td` 0 within 60 s of a tax time read from the rows (`hadd src ImperialTaxPaid`, else `tpay`, else `afocus tx`; the schedule is the scenario's, never a constant); `annex focus:` `afocus` set / drop per faction and `gfx` counts by `st` (both print "0 rows" on an older log).

Victory decision scenarios (judged live, offline tests check breakage only). `late` (L boost at
`lateMinutes`) gives a hegemony leader. 12/10: read the `vplan` rows of a rival at es 12 against a leader
at el 10 (`el`, `es` in the row): the response must be `accelerate`, level 0, and `bkill` must log no `war`.
No existing scenario holds that ratio on purpose; scenario JSON to add: `late.json` with a second boost
(`resAll` on the second faction at a hegemony within 20% of the leader's) so two factions race. A close race
without a leader: the same two-boost scenario, rows `bkill act leader` absent while `vplan` has no `lead`
and `soon`/`sd` name the nearest finish; with a gap above 30% of ETAs a leader forms at the usual gate. SUPERSEDED for a boost that puts both
factions past 20k hegemony (`closerace`: 17000 + the natural score): that is a race, the hegemony top is crowned at any lead (`bkill act leader`,
then `bkill act rival` naming the other), see "Two racers" below.
An imminent tax: a boost that puts the leader at `elr` under 5 (`imm 1`): `bkill act leader` must follow
within two passes of the nearest finish becoming strictly unique. With every victory blocked (the testbed's default) the
reader falls back to all three routes on (`en` 7; rules/bkill.py `_routes_enabled`), so a scenario that must show the real
route set names it in `allowVictories`.

**Two racers (build after 2b36dc6; replaces the no-leader expectation of the paragraph below for factions both past `LATE_HEG`).** `closerace` puts both factions at about 24-25k: that is a race, so the hegemony top is crowned after the `LEAD_CONFIRM` hold (`bkill act leader`, any lead >= 1, `eta_l` / `eta_2` need not be 0.7 apart), then `bkill act rival tgt <the other>` (once; `rival_off` when the gap passes LEAD_HEG x 1.4 or the second falls under 18k). Expected `vplan`: the other racer reads `lead` = the leader and `accelerate` (its `es` <= 0.8 x `el`) or `disrupt` / `intervene` (level 1 / 2, war on the leader); the leader's own row now reads `lead` = the rival (its `vplan` `lead` field names its target) and `accelerate` when it is clearly ahead, else `disrupt` / `intervene` on the rival. A rejected row of the old paragraph (`bkill act leader` while `eta_l` > 0.7 x `eta_2`, `vplan` with no `lead`, `lvl` 0 on both) is the expected output of the OLD rule. Still never expected: `cnobj` / `cnact` / `chbuy` m route rows (route off), `rt` `choam` / `gov`. Judge live: no leader flip between the two racers inside `OVERTAKE_K` x the distance to 30k (`bkill act leader` rows), no `rival` / `rival_off` pair closer than ~120 s.

**Close race, no leader (`closerace`).** Rows, per faction, after the L boost (game s 1350-1470): `vplan` `en` 1 on every row from game s 10 on (7 means the route read is broken); `bthreat` `rt` `heg` or `none`, never `choam` / `gov`; no `cnobj` / `cnact` rows and no `chbuy` with `m` route / bid (`m` stake rows, the income share every AI buys whatever its route, are expected), `cnest` reads `lim off` (the Governor route is off, `cnfin` unset). `vheg` rows: `h` 17000 + the natural score (about 24100-25700; 30000 reached right after the press, or any finish before game s 1530, means the grant is too big for this run), `tx` 1 on every row until the first tax, `td` falling from about 4-6 days at the boost (about 29 game s per day) to 0 at game s 1530 (first tax; then 2280, 3030), `tn` / `cn` / `fin` / `fin0` as `_live_hegfinish` prints. Expected finish: both factions finish on the same tax (no capture: tax 3, `td` 0 at 3030; the 3 nearest captures landing: tax 1) so their real days `d` in `bthreat` tie or sit within 0.7 of each other. Then: `bkill act leader` absent (or `tgt` null), `vplan` with no `lead` field, `plan` / `why` `none`, `lvl` 0, `rl` / `rs` `none` / `heg`, `soon` the faction with the nearer finish, `sd` its days, `sr` `heg`, `lim` `-`; no `bkill act level`, no `war` proposal, no `pdec` row against the other faction because of a plan. Judge with the numbers of the rows, not the scenario's intent: a leader is right exactly when the best padded `eta` <= 80 and <= 0.7 x the second (or one real `d` is strictly nearest and <= 5); then the other faction's `vplan` must be `accelerate` when its `es` <= 1.25 x `el`, else `disrupt`. The match must last past g 1530 (no finish before it: `vheg` `tx` 1 rows, with `td` reaching 0, precede any finish), and ends when a faction reaches 30000, expected g 2200-2800 (exit 4); a match of 12 real min at x8 covers g ~5000, enough. Failures: `en` not 1 (the allow-victory patch or reader), any `cnobj` row or `chbuy` with `m` route / bid (a route that must be off acted), `bkill act leader` while `eta_l` > 0.7 x `eta_2` and no imminent unique finish, `vplan` `plan` `deny` / `disrupt` with no `lead`, `td` not reaching 0 at 1530 (tax read wrong), a `bthreat` `rt` `choam` / `gov`.

## Diplomacy rows (`dsend` `dans` `dwar` `dbrk` `dtrt` `dtend` `dstat`, always on)

Observer rows of every offer, answer, war declaration and treaty start / end (docs/LOG-CONTRACT.md "Diplomacy rows", docs/REVERSING.md "Diplomacy transactions"). Read them with a line filter on the log (`grep "^AIMOD {e : d\(send\|ans\|war\|trt\|tend\)"`), pairing `dsend` and `dans` on (`f`/`to`, `ot`). Scenarios: an ordinary resource exchange (`dsend` r 1, then `dans confirm` r 1 within one AI tick; `dtrt` absent when the offer had no treaty), a bilateral pact (the same plus `dtrt`, `treaty` rows and `peace nt 2`), a refused or expired offer (`dans refuse`, exp 1 once age >= the duration), a forced truce (`fpeace` / bkill truce: `dans confirm` first, then `dsend`, `dtrt` with st0 War, st1 changed, the siege's `stop src AIOrders.onEvent` rows the same second). The goal end is `gfx st done`. `dbrk` and `dans act cancel` come only from a human (treaty window, `TreatyInput`) or a spy stealing an agent that sits in a pending offer: in a four-AI match `dans cancel` does not appear and `dbrk` appears only as the engine's `ImproveRelations` break (`r` 2, Peace to Peace) at each new pact start (11 rows in `20261217-134810`) or when a war declaration breaks an agreement treaty; to see a human / spy one, break a treaty by hand in the UI or steal an agent. A refused `dans` carries `sw` / `rw`: `sw` < `rw` means vanilla's weight check refused it. A held-siege `peace` refuse carries `sa` / `ph` of the order it protects (live check: every such row has `sa` non null and `ph` 4 or 5). Without `dsend` rows in a log from a build with the diplomacy observers the build report's `dip:*` counts say which original has no direct call site.

Status check (`dstat`, one row per change of a pair's status): `grep "^AIMOD {e : dstat"` and, for every row with `st1 War`, look for a successful `dwar` of the pair within one game second; the `plan consistency:` line's `unrouted war` counts changes without a match (treason by `onHostileAction`, effects), and it must equal the wars you can find by hand. Every `dwar` with r 1 has exactly one `dstat` st1 War before it; a `dstat` of a pair with no change never appears (st0 != st1 on every row).
`plan consistency:` reads an offer before a war only when it is a truce / pact (`ImproveRelations`) or a ForcePeace (the ones `pairs.py` holds PD_HOLD for): a vanilla resource or trade-agreement offer does not count. An order's end is its `stop` row or its `end` row (units dead or left), so `order kept after peace` needs an order with neither. `diplomacy:` `confirm failed` counts Invalid / MissingResources confirms; `stale re-confirm` (TradeExpired) is vanilla's alert loop after an answered offer and is noise.

Live check line (`mod.cmd log`, tools/scorecard.py `_live_diplomacy`): `diplomacy:` counts per kind, sent vs refused locally, accepted / refused / expired answers, wars declared by whom, treaties started and ended.
Live check lines (`_live_offercap`, `_live_pdec`): `offer cap:` offers with `sres`, the median / max qty-to-stock ratio against the giver's last `snap` (same units, verified on a real log), offers over ceil(0.5 x stock) (and of those `stl` Normal), and givers whose next `snap` (within 90 s) is under 10 % of the stock before; `pair decisions:` `pdec` by `act` and `why`, with a `dwar` line counting wars on a pact partner (open `dtrt` treaty or a successful `pdec` truce since the pair's last `dtend`: the war's own call logs its `dtend` first, so a truce whose treaty ended is no partner) or within 120 s of our own `dsend` (both must be 0).

Offer cap check (`rules/offercap.py`, always on; build report `offer-cap` 1). Read the `dsend` rows of AI-generated offers (`stl` Normal, `sres` the resources the sender gives, with `call Trading.doTrade` rows from the same game second): every `sres` quantity must be <= ceil(0.5 x the sender's stock of that resource) (stock at the offer: `snap`s come every 30 s and Plascrete / Influence / Solari grow up to ~60 % between two, so the live line takes the larger of the snap before and the next snap plus what the giver sent since the offer), and no giver's `snap` stock of an offered resource may fall below 10 % of its previous value in the window around an accepted offer. A Spice offer within 10 days of the next contract must leave the contract cost (tax every 750 game s). Without `dsend` rows in the log, use the `snap` pairs only.

Trade funding check (`rules/dipobs.py` `_leader_gate`, always on; live line `leader funding:` from `_live_leadfund`, row `dlead`). Needs a leader: a `vplan` row with plan intervene / disrupt / deny and `lead` set. Read: (1) every accepted deal (`dsend` r 1 + `dans` confirm, same `ot`) in which the leader is a party and the other faction's `vplan` plan is intervene / disrupt / deny must show a leader gain only of resources its route does not need (route heg: no Spice, no Influence; gov: no Influence; choam: no Solari), or a `dlead` row with `dfc` 1 (its Spice stock was under the contract cost within 10 days of the tax: check the `snap` `spi` and the next 750 s tax drop). (2) `dlead` act send rows have a `dsend` r = CannotProposeToFaction (index of the name in tools/ereason.json) at the same second; act answer rows have a `dans` act refuse. (3) No retry loop: the line must not say `refused sends repeat`; vanilla's doTrade runs again after a refused send (the refused send sets no `lastAITradeRequestTime`), so count `dsend` per pair per game minute against the baseline. (4) No `trap` rows from `build_dip_send` / `build_dip_answer`, and the next `dsend` after a refused one is normal (a refused draft stays as `activeTrade`; vanilla's own local refusals leave the same state). (5) Trade volume of the targeting factions to non-leaders unchanged within noise. Not checked offline: which deals a game makes.

## Pair decisions (`pdec`, with the old `dmz` / `pguard` / `bkill` / `fpeace` action rows)

Producers propose, `aimod_pdec` acts once per pair (docs/AI-POLICY.md 3b, docs/LOG-CONTRACT.md "Pair decision rows"). Read `pdec` with a line filter; `act` war / truce / force is a mutation (the producer's old row follows with the same `r`), `blocked` an engine refusal that is now waited out, `wait` live proposals with nothing runnable. Check in a live match:

- No repeated known refusal: for one pair and `why`, consecutive `blocked` rows with `r` PeaceGracePeriod (28) / WarGracePeriod (29) are at least the remaining window apart (the `dwar` / `dsend` rows show no repeat at all); MissingResources (16) is followed by a retry only after Influence grew by 10 (`inf`); UnitsInEnemyTerritory (74) is not retried every 60 s: after a `blocked` r 74 the pair shows only `wait` why `armies` (60 s throttle) while an army of ours is in a zone of the victim, and the next war ask (`pdec` act blocked / war) comes only after our last army left that zone (check with the `army` / zone rows of the same seconds).
- One decision per pair: at one game second at most one `dwar` or `dsend` per directed pair from our side; no `dwar` on a faction with a coalition `peace` accept (st 2) or within 120 s of our own `dsend`.
- `mod log` line `plan consistency:` (`scorecard._live_consistency`, every match) judges step 3's "no double response, contradictory declaration or stale offensive command" from the logged rows; the three counts must be 0. Double response: one offer (receiver, sender, `ot`) with two different `dans` answers (a failed confirm and its retry refusal do not count), or two acting `pdec` rows (war / truce / force) on the same directed pair at the same game time. A successful declaration counts as contradictory after sending or accepting a pact within 120 s, when `pdec.st` is 2, or when a verified mod seat with AI active lacks its own `pdec act=war` within one second. Missing decisions for vanilla, AI-off and unknown seats appear separately. Display filters still use the same session's control and decision evidence. A war that ends an open treaty is not one (every declared war does): the line `treaty broken for war N (info)` lists per war the `pdec` why, the treaty's age, the declarer's `bk` level and `bought y/n` (a `pdec` act force on the pair since the treaty started); a bought peace broken by a dmz / pguard / order war while its structure was ours is a bug (`pdec` act wait why `bought` is the intended row). `unrouted war` counts `dstat` st1 War (or `dbrk` st0 War in older logs without `dstat`) with no successful `dwar` on the pair within a second (status changed by a path that declares nothing, e.g. treason); it should be 0 except the known ArmyFight-on-partner path. With a `vplan` level >= 1 (`bkill` / `bk` > 0) no `pdec` act war why dmz / pguard / order on a faction other than that plan's leader (`pdec` act wait why `plan` instead); a `dwar` there is a bug. A coalition pact we offered keeps the pair at st 2 while our `vtgt` names its leader: no `pdec` war with st 0 against the member while that holds. Stale offensive command: an ArmySiege / ArmyFight `order` still alive more than 10 s after a treaty with its target's owner started (`stop` row by `oid`), issued while one was open (an `order` row after the `dtend` of the same game second is the war's own order, the same pass declares it; not counted), or a `strike` start inside one. `bcamp` names no target faction and is not judged; the chosen action is `pdec` `act` and the forgone gain only `lost` / `hold` (no plan row yet).
- Enclave, coalition pact and a nearly completed occupation compete (exit check of step 3): a scenario with a Harkonnen-style enclave village between two of our regions, a coalition member at war with us (our `bkv` level 1 and its own) and a siege of ours on one of that member's villages in Action. Rows: the `pdec` for the pair (`why` coalition, `hold` = the siege target, `lost` mask of the enclave war proposal if it was live), then `peace` act accept why coalition on the member's side or the `treaty` / `dtrt` row; the forgone gain is `hold` (the occupation) and, in `lost`, the enclave war. Unverified until a match shows it.
- Defense never fights a partner (`dtru`, rules/army.py `defense-truce`): in any match, every `order` row of type `Defense(...)` with act ArmyFight: the `phase` rows of that `oid` must not show `tf` = a faction we hold Peace with at that `g`, and no `dbrk` with `st0 War` (a break outside `dwar`) may follow a `fightb` of ours on a peace partner. `dtru` rows (f, a, to, src: defense / defworm / action) mark each unit taken for an enemy and dropped (once per faction per 30 s). Scenario: a Defense of a village attacked by one faction while a truce partner's army stands within 80 (f10f15b1: Harkonnen / Fremen / Qadwaz).

**CHOAM tree rows (`rchoam`, rules/research.py `_choam_cut`).** One row per change of a faction's stake plan (`plan` 1 / 0). Live check (`normal` match, build with this change): a faction that buys no shares (Atreides / Fremen with a poor stock, Harkonnen / Smugglers while `chbuy why path`) has `rchoam plan 0` from its first pick and no `rdev` act start of `GridexPlane` / `StructuredWarehouses` unless a pick's own chain needs `GridexPlane` (VeteranCrews, SpiceEnlightenment: then only that prerequisite); a faction whose `choam` rows show `sh1` at or past 10% of `tot` (or a `chbuy` row that is not `path`) has `rchoam plan 1` within a pass, `rsteer` `req` bit 32 and then `rdev` start of CHOAM Support. Check that a faction does not flip plan 0 / 1 every pass (more than ~4 `rchoam` rows per hour is a flap: the stamp lapses CH_PLAN_TTL 300 s after the last funded pass).

### Step 3 diplomacy cases (exit check; scenario `diplocase`, or any `fast` archive)

`mod log --score` prints `diplomacy cases:` (scorecard `_live_treatycases`: a count per case, so a case that never happened reads 0 instead of passing silently) beside `plan consistency:` (the verdicts: double response, contradictory declaration, unrouted war, stale offensive command, all must be 0). The chosen action and the forgone gain are the `pdec` rows of the pair (`act`, `why`, `r`, `live` / `lost` masks, `hold`, `inf`) and the `dsend` / `dans` rows (`stre` / `rtre`, `sres` / `rres`, `r`). Pass = every `plan consistency:` count 0 and each expected row below present; a case with count 0 is not exercised, not passed.
- **Both sides initiate a truce.** `diplomacy cases: both sides offered` (pact `dsend` of a pair in both directions within 60 s). Outcomes: `none sent` (both lacked the 150 Influence: `dsend` r MissingResources twice), `one sent` (one r MissingResources, the other r Success, then `dtrt`, `dans confirm` r 1, `peace` accept why coalition), `both sent`. Failure: `both sent` followed by a second `dtrt` / `dans` of the pair, an offer answered twice, `pdec` act truce on a pair that already holds a pact (`pdec` act truce twice at one second is `double response`). `diplocase` makes `both sent` possible (Harkonnen and Smugglers both funded); if it stays 0 the case is not exercised.
- **A partner's unaffordable bundle.** Sender side: `unaffordable pact offer` (`dsend` r MissingResources) and `pair signed within 120 s` (the other side paid). Expected rows: `dsend` r 16, `pdec` act wait why `quote` (`inf` under the price; no `dsend` at all while it holds; a `dsend` r 16 now means the quote missed a cost), no send before Influence covers the price (`pair decisions` check above), then the other side's `dsend` r 1 and `dtrt`. Failure: a refused pair never signs although the other side had the Influence, or a `dsend` repeat without growth. Receiver side (the asked resources missing at the confirm): `diplomacy:` `confirm failed N offers (... MissingResources)` and `dans` act refuse why confirm `fr` 16; AI matches do not produce it (an AI asks at most the partner's stock and answers within ~1.4 s), so it needs a human party; one such row must be a `refuse why confirm` with no `confirm` retries (`stale re-confirm` 0) and the sender's escrow back.
- **A third-party treaty.** `third-party treaty N (live order of a third faction on a party M, stopped by it K)`. Expected rows: `treaty` act skip for the observers who are not a party (`peace.py` treaty-scope), the third faction's `order` still running afterwards. Failure: K > 0 (a `stop` src AIOrders.onEvent of that order within 1 s of a treaty it is not part of), or its next `pdec` against a party naming the treaty as `hold`.
- **An old offer after a leader change.** `offers spanning a leader change` (a sent offer answered after a `vplan` sweep with another `lead`; sweeps are 60 s apart). AI answers come within 2 game s of the send, so it stays 0 between AIs; no scenario key delays an answer, so it needs a lever (a test switch deferring `tradeRequestReceived` by N s), a human party, or stays offline-only. When it happens: the answer row carries `why` lead (the leader gate) or `orig` for the answer under the new leader; failure: a `dans confirm` that feeds the new leader (a `dlead` row with `dn` 0 and no `dfc`) or a pact accepted against the new target.
- **An enemy becoming a partner.** `war->peace N (live offensive order of the pair M, alive 1 s later K)`: every offensive order of the pair must be stopped in the same second by `stop` src AIOrders.onEvent. Failure: K > 0, `plan consistency:` `stale offensive command` > 0, or a `dwar` of the pair inside `PD_HOLD` (`contradictory declaration`).
Forced by `diplocase`: Fremen cannot pay a pact (Influence 0 against 150) while Harkonnen / Smugglers / Atreides can: expect `unaffordable pact offer` from Fremen in the first sweep after the L boost and the other sides signing with it; `both sent` between funded pairs. Unverified: the scenario never ran (councils may spend the Influence start stock before g850).

## Assassination survival rows (`opsurv`, `opcell`, `opcfail`, `opvan`)

Scenario: a match where an AI faction is assassinated (an enemy with Assassination bought, Infiltration Cells and a level 3
Faction agent; `opbuy` cand shows `Assassination`). Per faction read: `opsurv` m 1 (detected: by, pc, det) -> `opcell` why det
(drop, n = sl while full) within `SURV_T` -> `opsurv` m 3 (search started) -> `opvan` op CellSearch per launch (`s` = the searched village; null `s` / `zs` / `zid` = the launch reported no target, a wrapper miss) -> `opsurv` m
5 / 4 (held) -> `opsurv` m 0 and `opcell` why end (cleared, slot released). Check: the first launch comes seconds after the
drop (`opcell` t to `opvan` t), no `opcell` why bkdrop for a member while m has bit 1 and no search yet, `opcfail` absent (`er`
is the refusal), `sol` stays >= 200 at the drop. Full operation bar with a campaign member (plan level 2, no Supply Drop) and a
detection together: exactly one `opcell` why det first, `bkdrop` only after m has bit 2 or 4.
`opcell` (drop only, no why = the assassination response) and `opvan`; they carry no detection time (read `ophold` held / started).

Live check line (`_live_survival`): `survival ops:` detection episodes per faction, seconds from the first m 1 to a started search, `opcell` by `why`, `opcfail` count (must be 0), and a held search not released after the detection cleared.
Scenario `assassim`: killplan with a 2-slot bar and unequal Solari, no forced operation; see its `_doc` for the rows to read. An absent `opatk` start means nothing was exercised.
Live check line (`_live_opvan`): `launches:` `opvan` count by `op`, and CellSearch launches with / without `s` (a null `s` = the launch reported no target).


**Kill estimate live check (rules/victory.py `kr`).** Every `vplan` row carries `kr`, the raw kill days of the faction's intervene on its leader (damage days of the life ratio + `VP_EXTRA` per further active main base, + `VP_ASM_D` assembly when no campaign runs); `kd` = `kr` x `VP_SAFE` (fresh / finish) or x `VP_KEEP` (run). A whole base reads `kr` about 538 (527 + 11) until a running campaign beats the prior pace. Check against the `bcamp` rows that follow: for each faction with `vplan` why intervene, `kr` at the start vs the days from that row to `bcamp` `kitend` / the base's death, and the life ratio drop per day in `bcamp bcp` (`life`). A Corrino leader with 2 active bases reads about 395 days more. A faction at `rej kill` with `kr` far past `elr` is the expected case. `rsteer` for the campaign owner: `dl%` uses `kr` / 1.5.


## Revision comparison and autonomous strategy release gate (`tools/revcompare.py`)

**Release gate criteria (not run):** with no external process, sidecar, goals file, or log reader running, verify the opening scenario (a rival nears a win; a truce with a second rival buys time to intervene) through a truce or refusal, a changed deadline, and continued independent activity. Compare target retention, missed opportunities, losses, and time to the next scoring event against the previous revision with `tools/revcompare.py` over several seeds per revision (a single pair only shows a direction). Stop adding abstractions if decisions are unchanged. Use normal resources and enabled victories for win claims (the benchmark below disables Hegemony, Political, and Economy victories, so use focused scenarios for deadline accuracy, lost home territory, failed taxes, and parallel progress). Claim stronger play only when comparable match outcomes support it.

`.venv/Scripts/python.exe -B tools/revcompare.py OLD.log NEW.log` (~20 s for two 50 MB logs). Per AI faction (those with `snap` rows) and summed, per game hour (`g`): retention = `afocus` ended by `gone` / `done` over all ended (`late` / `swap` = abandoned; no `done` row is logged), `strike` end `done`, `strat` drop `done`, ArmySiege `end` Success; missed = rows where a gain was on offer and not taken (`pdec` blocked / wait, `chbuy` price / budget / refused, `disc` refusals, `raid` refuse, `afocus` drop gone, `strike` end ran / weak, `strat` drop weak / slow); losses = `odead` armies, `snap` `structs` drops; scoring tempo = Annex Success `end` rows (mean s between, s to first) and `vheg` `h` gained. `decisions: overlap` = sum of per-hour minima / maxima over the decision row kinds (100% = identical); the lines below it are the largest per-hour deltas. Limits: two matches differ in seed and seating, so only large, same-direction shifts mean anything; `structs` counts built and captured structures; an Annex Success is a capture only when the order ended Success; focus churn (`re-set same tgt`) is a defect signal, not a score.

**Roleplay ban live check (`roleplay` scenario; `_live_roleplay` in tools/scorecard.py).** `mod log --score` prints one line per `rpon` row: `roleplay Atreides->Fremen until match end: <verdict> | voluntary dwar n | War without dwar (treason or an effect, unattributed) n | blocked n [src xN (g first..last, M/E last)] | dtru n | expired at g T`. A pass: `rpon` x2 before the first `pdec`; each line `ok` (`rpblk` rows or `dtru` rows on the pair, so the ban bit); `voluntary dwar 0` (any `dwar` of the pair before `until` counts, even a refused one); `War without dwar 0` (a `dstat` Peace / Tribute -> War of the pair with no same-pair `dwar` within 1 s is treason or an effect: read the rows around it, `f` = attacker is inferred and unverified); no `EXPIRY BUG` (an `rpblk` row after `until`). `VIOLATION` fails the match. `inconclusive (the ban never bit)` is not a pass: the pair never tried, rerun (matches are not deterministic). No `rpon` row, no line. Every `rpon` row of this scenario carries `src` scn; no `rpoff` row appears before `until` and exactly one per timed rule after it (the table is the only reader; nothing else changes).


## Spice shortfall (`tneed` `tcand` `tdec` `tsend` `tsettle` `tpay` `tin`, rules/trade.py, always on)

Scenarios `spiceshort` (Harkonnen starts with no Spice, the other four with 1500: a shortfall before the first tax at g 1530 and partners that can sell) and `spicenone` (nobody has Spice: declining is the sensible answer). Both are `fast` without the L macro's wars and Hegemony grant; neither forces an action. Use `mod testbed on --scenario spiceshort`, `mod match 30` (the tax is at g 1530; `tneed` appears at g ~1260). Check: `tneed` set, `tdec`, `tsend` r 1 with `stl`, the `dsend` / `dans` rows with the same `ot`, `tneed` clear, `tpay` ok. `tools/tradeledger.py <log> --attempts` joins them. In `spicenone` expect `tdec` none why `nopartner` and no Spice offer. Never run live yet.
- Village strike credit (live check, `normal` match, level 1 vs a leader): after a `footgo` on V the `footcap` `jc` of each member is only power near V: a member whose `footsg` shows `n 0` adds none, and no member sieges V alone at under the bar (`footsg` P vs H at 1.2x) for long. `raid skip why foot` on V stops within `BC_FF_GO_T` + walk of V's pick when no `footgo` came, then a `raid` Liberate or the press's Annex takes V.
- Village strike launch gap (live check): a `footcap` P above the bar with no `footgo` for 60 s must show a `bcamp vswait` row with `K + gc` under `need`; the armies standing in V's ring (`footsg` ni) are then the straggler wait, not a missing post. A `footgo` for V by one member is followed by the partners' own launches within `wd` s (their claim refusals `claimx` / `ownrel retreat` are the army theft, not the strike).
- Strike backing (live check): after a `footx` why 1 on V in a village strike, `bcamp foot` rows (act `foot`, tgt V) and `vs_back` ArmySieges follow, no `ownrel` why `order` prio 10 on the members' armies at V within CLAIM_TTL of it, and the partners' `footcap` `jc` stays above 0 while those armies stand at V.
