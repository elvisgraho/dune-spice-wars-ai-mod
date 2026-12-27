# Combat testbed

Starts a random-map match with 4 AI factions that already have armies, money and war declared, so combat starts within minutes.

## Use

```powershell
ai-mod\mod.cmd testbed on      # game closed; re-run after editing scenario.json, patches/data.json or anything in tools/ (boot files are built only here)
ai-mod\mod.cmd launch          # or start normally
```

1. Main menu: press **O** → the match starts loading (no lobby).
2. In game: press **P** once. You become AI too, speed ×4. Diplomacy is left to the AIs (no forced war, so truces survive pressing P again after a Tab).
3. Press **L** to mark an incident (or trigger a scenario's late macro), **F9/F10** for speed 2/4, **K** to toggle fog, or `/` for the console.
   Tab/Shift+Tab takes control of a faction and can switch its AI off, as can a player Landsraad vote.
   Press **P** to restore the AIs. Check the report's AI-off windows before judging behavior.

### Unattended match (agents)

`ai-mod\mod.cmd match [minutes]` runs for up to 17 real minutes by default. It uses the speed and late macro schedule saved by `testbed on` (reinstall to apply scenario edits). The driver uses an existing game window in the selected game directory or requests a Steam launch, waits up to 180 s for that window and gives a new launch 14 s to reach the menu. It keeps the same process ID for input, sampling and shutdown; an explicit `-ProcId` must match a window in `-GameDir`. At the end it requests a normal close and allows 30 s before forcing exit.

- **Input & startup:** The driver posts `O` to the game window and waits up to 120 s for positive game time in new log rows. A timeout in posted mode triggers one retry with foreground input (`mod match N --fg` starts in foreground mode). If focus cannot be confirmed the driver exits before sending keys. After startup it confirms `P` before `Tab` and `F10`. Python helpers use the mod's `.venv` when present.
- **Driver checks:** `match.ps1` waits for `g > 0` in `game.log` before `P`, then confirms every seat of `Player.__constructor__` gets `Faction.set_isAI ... a1 : true` from `<none>` (up to 3 presses, else `FAIL` and exit 3). The `L` boost is verified both by `Console.runCommand` trace rows (within 12 s of `L`, up to 3 presses if none ran, `WARN` if partial) and by the `bthreat` hegemony delta (≥90% of `resAll Hegemony` read from `prefs.sav` via `hxser`). Stalled game time `g` for 75 s exits 4 (printing recent `placeVotes` rows if stuck on a council). Exit codes: `2` = crash, `3` = never started / `P` never took, `4` = frozen. An `elim` row does not stop the match (`ELIMINATED: <faction> (<reason> g<g>)` is logged and play continues; `rules/elim.py` skips the result screen so it does not partial-pause the game).
- **Match end:** The runner polls `game.log` every 5 s (`tools/winrow.py`) and performs a clean close at the first `win` row (`end: win <victory> <faction> g<g> blk<0|1>`; `blk=1` is a blocked milestone, `blk=0` is a real win; `tools/matchoutcome.py` classifies). Without a `win` row it stops at the time cap (`end: time`). Test: `tools/test_winrow.py`.
- **No screen capture needed:** Old `keybd_event` + `SetForegroundWindow` or computer-use screenshots disrupt fullscreen focus; `mod log` (`HEALTH`, game time, AI-off windows) is the verification check.

`ai-mod\mod.cmd testbed off` restores vanilla (boot files from `backup/`, pack removed, `prefs.sav` macros/fog/seed restored). The prefs snapshot (`work/state.json` `prefs`) is taken once before the first `testbed on` modifies `prefs.sav` and never re-taken while present. Slots holding only testbed-emitted commands (`mod.clean_macros`) are stored and restored empty; if a snapshot was lost while testbed macros remained, `on`/`status`/`off` warn and restore those slots empty.

## What `testbed on` changes

| Change | How |
|---|---|
| AI decision logging (`ai-log`) and behavior rules wired by `tools/behave.py` | appended functions and redirected calls in both boot files (`hlboot.dat`, `hlbootdx.dat`); behavior catalog in `docs/AI-POLICY.md` |
| Dev console + admin hotkeys always on | 1 byte in `Main.initPrefs`, both boot files (`admin-always-on`) |
| Skirmish factions limited to `factions` | data: `gameMode.Default.props.playableFactions` (also limits the normal Skirmish lobby) |
| Map `AllFactions` resized to `mapCells` (vanilla 200; 130 ≈ Medium, for faster contact) | data: `mapType.AllFactions.props.numCells` |
| Each main base spawns `armies[faction]` at start | data: `structure.<base>.startUnits` (after the ornithopter) |
| Big starting stockpiles | data: `faction.startResources` (non-mode entries); applies to all modes while installed |
| Your `patches/data.json` AI changes | same pack (`testbed.pak`), so you test your mod |
| O/P/K/L/F9/F10 macros and scenario fog setting | `prefs.sav` (`shortcutCommands`, `admin.noFog`) |

- **`noFog`:** Game-wide (`Faction.applyVisibility` reveals every cell for every faction, AI included). The testbed runs with fog on (`noFog: false`); pressing **K** removes fog for every AI too. Factions start with 1000 Intel and 10 agents (`startResources`) for operation tests.
- **Map seed:** Stored in `PREFS.seed` (random only when `0`). A scenario's `seed N` O-macro line persists in `prefs.sav` until `testbed off` restores the snapshot or another scenario sets `seed N` / `seed 0`.
- **Difficulty & victories:** `allFactionsNewGame` hard-codes **Insane** for AI seats (overridable via `aiDifficulty`; the human-slot faction reads Medium after `ai true`). Hegemony, Political and Economy victories are blocked by default unless unblocked via `allowVictories`, so matches run to military supremacy.

## Scenario knobs (`testbed/scenario.json`)

Base keys: `factions` (2–7 from Atreides/Harkonnen/Smugglers/Fremen/Corrino/Ecaz/Vernius; DLC factions require the DLC), `humanSlot` (index in data order of the faction you start as), `mapCells`, `noFog`, `startResources`, `armies` (unit ids belonging to that faction), `constants` (`{"AI_X": 5}` or per-difficulty list), `macros` (key → console lines; `{WAR_ALL}` expands to War between all `factions`, `{humanSlot}` to the index).

Overlaying variants: `mod.cmd testbed on <name>` (or `--scenario <name>`) overlays `testbed/scenarios/<name>.json` onto `testbed/scenario.json`. Top-level keys replace; later builds and `mod match` remember the active scenario until the next `testbed on`.

Additional scenario keys (absent = default unchanged; invalid values abort `testbed on`):
- **`speed`** (`1–20`, default `4`): rewrites every exact `speed 4` macro line (`P`, `F10`, `L`) to `speed <v>` (`F9`'s `speed 2` stays). `lateMinutes` remains "real minutes at ×4" (`mod match` converts it to `lateMinutes * 60 * 3.75` game s, capped at `lateMinutes * 4 / speed * 2` real min). Above ×5 the engine's frame clamp (1/30 s) tightens, so measure real speed from `t`/`g` rather than nominal speed.
- **`aiDifficulty`** (`Easy` | `Normal` | `Hard` | `Insane`, default `Insane`): patches the hard-coded difficulty constant in `allFactionsNewGame` (`ai-difficulty-<level>`, `boot.py`), controlling `faction.startResourcesByDifficulty` (+500 Solari / +200 Plascrete on Hard; +1000 / +400 on Insane; none below) and per-difficulty `AI_*` constants. The human-slot faction still reads Medium after `ai true`.
- **`allowVictories`** (subset of `["Hegemony", "Political", "Economy"]`, default `[]`): patches `gameplay.blockedVictories` (`allow-victory-<name>`, `boot.py`) so `Game.isVictoryAvailable` returns true for the listed victories.
- **`factionResources`**: per-faction overrides on top of `startResources`. Note: `startResources` above storage caps (`resource.stats[0].baseStock`: Authority 500, Influence 200, Manpower 300, Plascrete 5000) are clamped by the game unless raised with `resourceCaps`.
- **`resourceCaps`**: raises `baseStock` storage caps across all factions for the match (e.g. `{"Authority": 1500}`, `{"Influence": 1200}`).
- **`grantDevelopments`**: `{"Fremen": ["SupportStructures"]}` copies a development's attributes onto that faction's trait at game start (hidden; researching it later stacks). Unknown faction/dev ids fail the build.
- **`switches`**: build-time test levers applied via `AIMOD_SWITCHES` in `thresholds.py` (re-patches boots and recorded in `.meta.json`; unknown names abort `testbed on`):
  - `VANILLA_FACTIONS`: list of faction kinds routed to vanilla AI via `rules/vgate.py` (`vanilla_gate` skips the tick chain and rule wrappers; hooks/crash fixes/`ai-log` and global `testbed.pak` data edits remain). Empty list emits nothing (byte-identical build).
  - `LOG_OFF` (`true`/`false`): `aimod_log` returns immediately (no AIMOD rows written; hooks stay on; run `mod match N` by real minutes and inspect `memory:` growth).
  - `KILL_DAYS_DIV` (`>= 1`, default `1`): divides `VP_FULL_D` and `VP_ASM_D` in `rules/victory.py` so base-kill `intervene` plans trigger in fast matches (`killplan`).
  - `COST_LOG` (`true`/`false`, default `true`): disables `cost` timing rows when `false`.
- **`dataMods`**: list of testbed-only data edits simulating external mod content (runs first so added ids can appear in `factions`): `{"op": "clone", "sheet", "from", "id", "set": {...}}` or `{"op": "cloneFaction", "from": "Corrino", "id": "ModCorrino"}`. Rows are appended into `testbed.pak` and read via `work/data.effective.cdb`.

### Scenarios (`testbed/scenarios/*.json`)

All 35 scenario overlays currently on disk:

| Variant | Key Knobs | Purpose |
|---|---|---|
| `altar` | `lateMin=1`, seed `5705907` | Altar capture-ownership reproduction on `raze` setup (`mod match 14`). |
| `assassim` | `speed=8`, `KILL_DAYS_DIV=200`, unequal `facRes` | Assassination detection & campaign demand on a 2-slot operation bar (`killplan` base). |
| `bench-enabled` | `speed=8`, all 3 victories enabled, normal start | Benchmark template (`--tier enabled`): ends at first real `win blk=0` or cap. |
| `bench-late` | `speed=8`, normal start, `lateMin=0` | Benchmark template: unboosted 150 game-min match reaching late-game base-kill phases. |
| `bench-late-adv` | `speed=8`, `fast` stockpiles/armies, no grants/L | Benchmark template: equal advanced start for comparing late combat against itself. |
| `bench-normal` | `speed=8`, vanilla start + Insane bonus, no L | Benchmark template: 90 game-min normal-resource match (victories blocked). |
| `choamcouncil` | `speed=8`, `Hegemony`+`Economy`, `Influence` cap 1200, `lateMin=6` | Concurrent council (g1200/1800), CHOAM opening (g900), and Hegemony deadline (`mod match 9`). |
| `choamcouncil-nomil` | Same as `choamcouncil`, `Economy` only, no Hegemony grant | Control repeat of `choamcouncil` without the Hegemony deadline. |
| `choamlead` | `speed=8`, `Economy` only, Smugglers 420 shares / 3000 Solari | CHOAM leader route & money-limited disruption test (no Hegemony grant). |
| `choamlead-cd` | `speed=8`, `Economy` only, Smugglers 400 shares / 25000 Solari | CHOAM leader test where cooldown/pool rather than Solari limits the win. |
| `closerace` | 2 factions (Atreides, Harkonnen), `speed=8`, `Hegemony`, `lateMin=6` | Close Hegemony race & two-racer / spice-tax check (`resAll 17000` + `res 600`; `mod match 12`). |
| `corrino-dom` | Atreides/Harkonnen/Smugglers (vanilla) vs Corrino (mod), all victories | Corrino 1v3 base-kill domination test (Corrino in slot 3, Medium AI vs 3 Insane vanilla). |
| `diplocase` | `speed=8`, `Influence` cap 1200, Fremen Influence 0 | Step 3 diplomacy exit check (unaffordable pact, bilateral offers, war→peace; `mod match 13`). |
| `fast` | `speed=8`, `lateMin=1`, `raze` grants, seed `5705907` | Fast full combat/campaign test (`raze` at speed ×8). |
| `fast8` | `speed=8`, `lateMin=1`, `raze` grants (no fixed seed) | `raze` at speed ×8 without overriding `PREFS.seed`. |
| `govhold` | `govlead` + `charter DuneGovernor Harkonnen` in L | Sitting Governor hold / `LossOfRights` deny / Political tenure win test (`mod match 20`). |
| `govlead` | `speed=8`, `Political` only, `Influence` cap 1200, `CouncilSpeaker` grant | Governor charter pursuit & deny check (`mod match 20`). |
| `govopen` | `govlead` + rivals starting at Influence 0 | Governor pursuit that stays viable at Council 1 (avoids early hopeless drop; `mod match 25`). |
| `killplan` | `fast` + `KILL_DAYS_DIV=200`, L `res Hegemony 4000` | Level-2 `intervene` base-kill wave & re-arm test in a fast match (`mod match 20`). |
| `lardah` | `campaignTarget` Harkonnen→Lardah, `Authority` cap 1500, seed `5705907` | Lardah foothold capture & worm-recovery reproduction (`mod check-lardah`). |
| `late` | `lateMin=6` | Late-game leader containment after 6 real min of normal play. |
| `modded` | 5 factions (`ModCorrino`), `dataMods` cloned unit & mission | Unknown-content generic AI compatibility check (`mod match 12`, expect zero `trap`/`rfail`). |
| `normal` | Vanilla start/units, `aiDifficulty=Normal`, all 3 victories, `speed=8` | Realistic unboosted Normal-difficulty game ending at first real victory. |
| `opzone` | `fast` + `opTest` (`TToxicVapors`) | Forced Toxic Vapors zone-escape verification (`mod check-opzone`). |
| `pivot4` | `Political` only, P-macro `CouncilSpeaker` + wars, Smugglers vs Harkonnen | Pivotal 4th-player council vote test (Atreides+Smugglers can outvote Harkonnen; `mod match 9`). |
| `pivot4-b` | Same as `pivot4`, Smugglers at war with Atreides instead | Counter-alignment variant of `pivot4` (one war line changed). |
| `raze` | `lateMin=1`, `grantDevelopments` (Hark/Smug/Frem), seed `5705907` | Short base-kill Raze campaign test at speed ×4 (`mod match 20`). |
| `roleplay` | `fast` + `roleplay` (Atreides↔Fremen bans, Fremen timed to g2400) | Static scenario `forbidDeclaration` ban verification (`mod match 13`, `mod log --score`). |
| `roleplay_adviser` | `fast` + `roleplay` (Atreides→Harkonnen scenario ban) | Scripted sidecar adviser-rule live check (`testbed/steer_plans/roleplay_adviser.json`). |
| `spicenone` | `spiceshort` variant with 0 starting Spice for all factions | Spice-shortfall control where no partner has surplus Spice to sell. |
| `spiceshort` | `fast` + Harkonnen 0 Spice, others 1500 Spice | Autonomous Spice-shortfall trade check before first tax (g1530). |
| `vanilla4` | `fast` + `VANILLA_FACTIONS` = all 4 factions | Memory baseline isolating vanilla/hook working-set growth from our tick chain. |
| `vanilla4quiet` | `vanilla4` + `LOG_OFF=true` | Memory experiment isolating AIMOD row writing from vanilla/hook memory growth (`mod match 21`). |
| `vsvanilla` | `fast` + `VANILLA_FACTIONS=["Atreides"]` | Mixed-play isolation arm (1 vanilla Insane AI vs 3 mod AIs). |
| `wormtest` | `lardah` setup + `wormTest` (36 episodes) | Forced sandworm flee/release verification across Regroup/Engage/Resupply (`mod check-worm`). |

**L-macro & boost notes:** Starting Hegemony in `startResources` is ignored by the engine, so scenarios boost Hegemony via `resAll` / `res` in the `L` macro (`res` targets `game.me`, which follows `Tab` — confirm the recipient via `bthreat`). `charter CouncilSpeaker <faction>` / `charter DuneGovernor <faction>` set up Political tests (`pilotcheck.py` verifies both `scenario L macro lines` via `Console.runCommand` traces and `scenario charter grant`). Both `hlboot.dat` and `hlbootdx.dat` are patched; which renderer the launcher chooses is unverified.

### Roleplay policy (`roleplay`)

```json
"roleplay": {
  "Atreides": [{"kind": "forbidDeclaration", "faction": "Fremen"}],
  "Fremen": [{"kind": "forbidDeclaration", "faction": "Atreides", "untilGameS": 2400}]
}
```

Bans voluntary declarations of war by an actor on a victim (`untilGameS`: absolute game s, omitted = whole match; `rules/roleplay.py`). Defense remains allowed. Reaches the boot build like `campaignTarget` (without it `aimod_rpban` is always false and boots are unchanged). `testbed on` rejects the entire policy for unknown/absent factions, self-bans, duplicate pairs, unsupported `kind`/extra keys, bad `untilGameS`, >4 rules per faction, an actor in `VANILLA_FACTIONS`, or the human-slot actor without an `ai true` macro.

Live verification (`roleplay` scenario, `mod log --score`, `_live_roleplay` in `tools/scorecard.py`): prints one verdict line per `rpon` row. A pass requires `rpon` ×2 before the first `pdec`, each line `ok` (`rpblk` or `dtru` observed so the ban bit; `inconclusive` means the pair never tried — rerun), `voluntary dwar 0`, `War without dwar 0`, and no `EXPIRY BUG` (`rpblk` after `until`). Row definitions (`rpon`, `rpoff`, `rpblk`, `dtru`): [LOG-CONTRACT.md](LOG-CONTRACT.md).

### Campaign target pin (`campaignTarget`)

Natural campaigns choose foothold villages by distance rules, so a reproduction needing a specific village can miss it. Setting `"campaignTarget": {"Harkonnen": "Lardah"}` (`lardah.json`) pins that faction's foothold capture (`rules/bkcamp/muster.py`) to the village with that `placeName`. The key is recorded by `patch_boots` so switching scenarios re-patches; without it both boots stay byte-identical.

- **Scope:** Holds while the village exists and is not owned by the faction, skipping distance gates (`FF_MIN`, stepping-stone range) and early exits for partner footholds or nearby staging structures.
- **Preserved checks:** Eligibility still requires neutral or leader ownership, non-deep-desert, not besieged/occupied by another faction, affordable Annex cost against current Authority, no other member's claim, and passing the muster power test (`BC_FF_K` × defenders). If the pin fails a check or disappears, normal foothold selection runs for that pass.
- **Not pinned:** The base-raze target (the leader's main base) is never pinned; `campaignTarget` is a testbed lever, not AI behavior.
- **Diagnostics:** Check `bcamp` `act=pin` (fired once when applied) and `act=pinx` (why a live pin lost a pass: `auth`/`cost`/`claim`/`power`/`other`), plus general foothold/reachability rows (`bcamp` `footx`/`footcap`/`footsg`/`mskip`/`pmx`, `mflux`) documented in [LOG-CONTRACT.md](LOG-CONTRACT.md).

### Worm-test episodes (`wormTest`)

`"wormTest": {"every": s, "max": n, "orders": ["Regroup", "Engage", "Resupply"]}` emits `aimod_wormtest` (`tools/rules/wormtest.py`; recorded by `patch_boots`, byte-identical when absent). At most once per `every` game s and `max` times per match (36 in `wormtest.json`), it selects an AI army on an eligible order kind (`Military` Regroup, `Military` Engage, or `Resupply` walking — honoring a 40 s `WTEST_GRACE` window for the current turn's kind) that passes `canBeWormTarget` with no worm within `WORM_NEAR`, spawns a non-instant worm (`State.spawnDebugWorm`) 45 units away on worm-strikable sand, and logs `wtest`.

- **Command:** `ai-mod\mod.cmd check-worm` runs `testbed on wormtest`, a 10-minute match, strict log checks, and the episode summary (`mod log FILE --worm-episodes` replays it on an archive).
- **Pass bar:** Exit `0` requires ≥3 warned episodes per order kind; otherwise exit `3`. Each episode reports first `wflee`/`wlet` within 25 s, `weaten`, order fate within 60 s, `wrel` release phases, and linked `Cancel` count.
- **Limits:** Proves flee/release mechanics on demand at a fixed spawn distance; does not prove natural-worm timing or distinguish a second natural worm arriving during the episode. Row fields (`wtest`, `wflee`, `wfree`, `wcut`, `weaten`): [LOG-CONTRACT.md](LOG-CONTRACT.md).

### Forced operation-zone casts (`opTest`)

`"opTest": {"every": s, "max": n, "op": "TToxicVapors"}` (`opzone.json`) emits `aimod_optest` (`tools/rules/optest.py`; recorded by `patch_boots`, byte-identical when absent). Once per `every` game s globally (up to `max` per match), it applies `TToxicVapors` (`TraitsManager.apply`, temporary `OPZ_OP_T` 90 s, no caster faction) to the zone of the first non-harvester army in a clean zone and logs `optest`. Only `TToxicVapors` is supported; mechanical-only armies take no `TToxicVapors_Armies` and yield `INCONCLUSIVE` (rerun).

- **Command:** `ai-mod\mod.cmd check-opzone` runs `testbed on opzone`, a 10-minute match, strict log checks, and matches each `optest` cast to the army's first `opz` row within 30 game s (`ch`, `left`, `hp`, `gain`, `ex`) plus global `go`/`stay` counts.
- **Pass bar:** Exit `0` when every cast applied (`ok=1`) and received a decision; exit `3` otherwise. Row fields (`opz`, `optest`, `opcast` `MToxicVapors`): [LOG-CONTRACT.md](LOG-CONTRACT.md).

## Reading what the AI did

After a match (game can stay open), run `ai-mod\mod.cmd log [FILE]`. Full logs and `.meta.json` sidecars are archived in `work/logs/` (because the game overwrites `game.log` on launch). For all log row kinds, field semantics, units, and join rules, see **[LOG-CONTRACT.md](LOG-CONTRACT.md)**.

### `mod.cmd log` CLI & flags

- **Default report:** Health (uncaught game exceptions, caught rule failures) and evidence-linked findings first, then faction outcomes, campaign base HP/damage per attack window, command sources, cost summary, and log-volume contributors. Historical AIMOD-only logs report game health as unavailable.
- **Views:**
  - `--details`: full timeline report (military orders, force sizing, phase changes, outcomes, marks, rejected picks, operations, awareness, rule diagnostics; awareness flags `S/V/M/L/H` = sand, visible, moving, losing supply, hostile zone; `raid:<kind>` = neutral raiders, `*` = targeting this faction).
  - `--all`: include non-military orders in `--details`.
  - `--score`: per-faction scorecard (`tools/scorecard.py`: siege outcomes by action, hunts, raids, rallies, doctrine, economy, end-of-match army census, live-check lines).
  - `--json`: machine-readable feedback (`schema_version=2`), coverage, all findings, and `cost`.
  - `--events-jsonl`: normalized per-row JSONL stream (schema v1).
  - `--raw`: raw AIMOD lines.
  - `--around MM:SS [--window 60]`: timeline of decisions near a game time (e.g. an `L` mark).
  - `--worm-episodes`: worm-test episode table (`wormTest`).
- **Filters & checks:** `--faction NAME` (exact `f` match; see attribution rules below), `--event KIND` (repeatable), `--entity ID`, `--order ID`, `--session N`, `--strict` (exit 2 on damage/schema/integrity/error issues).
- **Logging knobs (`testbed/ailog.json`):** `micro` defaults to `mode=changes` (omitting repeated identical states; `dact` remains complete). Set `micro_repeats=true` or add traced functions in `testbed/ailog.json` and re-run `testbed on`.
- **Command-conflict diagnostics (`mod.cmd log --json --faction X`):**
  - `command_conflicts`: successive accepted `dact` rows for the same army within 0.5 game s (Move ↔ Fight/Siege, target switches, or >90° Move reversals >2 units away; 3 switches warn).
  - `command_repeats`: same source, army, action, and target/point within 2.1 game s.
  - `approach_repeats`: cross-source repeat within 5.1 game s where the army closed >1 unit toward the original point.

### Offline analysis tools

| Tool | Invocation / Role |
|---|---|
| `tools/aireport.py` | Core AIMOD log parser (`parse_lines`), fight-balance pairing (`fightb`/`fpw`), and `--details` text formatter (invoked via `mod log`). |
| `tools/scorecard.py` | Per-faction task/economy scorecard and live-check lines (`mod log --score`). |
| `tools/combatreview.py` | Library (`combatreview.review`): offline combat opening, attempt, and deduplicated outcome reconstruction over `logdata.usable` + `matchoutcome.cut_rows` (order paths, `bcamp`, `raid`, `hunt`, `strike`, CF-2/CF-4 rows). |
| `tools/strategyreview.py` | Library (`strategyreview.review` / `cached_review`): 4-player race review keeping decision-time vs retrospective views separate and cutting at `matchoutcome.cut_rows`. Companion CLIs: `tools/strategyagg.py` (group aggregation), `tools/strategyexp.py` (`validation/experiments.jsonl` hypothesis/result store). |
| `tools/pilotcheck.py` | `python tools/pilotcheck.py work/logs/<archive>.log` — verifies launch record binding, boot hashes, `VANILLA_FACTIONS` controls, start resources, `win` vs `allowVictories`, L-macro `Console.runCommand` rows, and charter grants (`ok`/`mismatch`/`unknown`). |
| `tools/econjoin.py` | `python tools/econjoin.py LOG... [--part research\|build\|gear\|economy\|heg] [--json]` — joins `rdec`/`rdev`/`rsteer` to first-use consumers and `bstart`/`bdone`/`rdem`/`bstall` to `snap` rates. |
| `tools/matchoutcome.py` | `python tools/matchoutcome.py LOG... [--tally] [--json]` — classifies sessions (`win`/`milestone`/`censored`) and damage flags per revision. |
| `tools/ownership_report.py` | `.venv\Scripts\python.exe tools\ownership_report.py LOG [--from MIN] [--to MIN] [--by-minute] [--json]` — per-faction/minute army command conflicts, reversals, claim overrides, and `strat` press outcomes. |
| `tools/bench.py`, `tools/benchmetrics.py` | Benchmark matrix runner and per-archive / paired metrics (see [Benchmark](#benchmark)). |
| `tools/revcompare.py` | `.venv\Scripts\python.exe -B tools\revcompare.py OLD.log NEW.log` — per-hour two-log revision diff (see [Revision comparison](#revision-comparison-and-autonomous-strategy-release-gate-toolsrevcomparepy)). |

`reversal` counts overlapping triples of successful commands where the same army returns to
its first action and target within eight game seconds. Moves use the sent point with a 12-unit
tolerance. The middle command must differ from both ends. The return time determines the minute.
Review the writer sequence and nearby events before judging a reversal. A ranged unit stepping
back and resuming fire can be intentional.

### Data contracts and exports

- **Entity, order & session matching:** `--entity ID` matches nested entities, numeric village targets, parent structures (`open`, `bdead`), order rosters, and army ID lists (`open`, `occ`, `mflux`, `sact`). `--order ID` matches `oid` only. Clock resets >1 s split concatenated logs into separate sessions so reused match-local IDs never merge; detailed views require `--session N` on multi-session logs. App seconds `t` are never substituted for game seconds `g` in timing metrics; unfamiliar or null order-end reasons group under `Other` (exact values in JSON).
- **Faction filtering (`--faction`):** Explicit `f` takes precedence. Without `f`, the filter includes damage/kill participants (`lasts` can match too; only `kl` names the recorded killer), `sown` previous/new owners, `weaten` victim owner, and `rsfull`/`rsnoslot` owner. One incident can appear in multiple factions' filtered views; use unfiltered logs for match totals.
- **Schemas & validation:** Feedback JSON uses `schema_version=2`. `--events-jsonl` emits record schema v1 with full source SHA-256, physical line number, session, deterministic `record_id`, parse status, and validation errors (non-finite values become `null` with errors; failed rows retain raw excerpts). `logdata.prepare` validates every row against the archived build's schema ([LOG-CONTRACT.md](LOG-CONTRACT.md)), falling back to 16-kind checks for pre-contract archives. Invalid or partially recovered records are excluded from behavioral metrics.
- **Strict mode (`--strict`):** Emits output, then exits `2` on parser/schema errors, missing core game clocks, invalid UTF-8, archive integrity failures, logged game/rule errors, or zero selected records. Behavioral warnings alone do not fail `--strict`. Example:
  `mod.cmd log --events-jsonl --entity 7729 --event dact --strict`
- **Format-3 archives:** Preserve original bytes and line endings with atomic writes; `.meta.json` binds content, source map, and metadata by SHA-256 (`metadata_sha256`). Launch metadata is verified separately against the recorded pack, installed boot hashes, and log time. Step-probe source locations require verified binding and a matching installed build; legacy format-1/2 sidecars remain readable with maps withheld as `legacy_unbound`. Concatenated sessions never share one sidecar's source map.

## Goal transport (read-only)

Delivers and acknowledges external goals/rules/requests/commands via `work/goals.json` (code: `tools/rules/goals.py`, `tools/goalfeed.py`, `tools/goalspec.py`).

1. Install with `mod.cmd testbed on` (game closed).
2. Start a match. Within `GOAL_POLL_T` (5 game s) of the first AI tick, `game.log` logs `gsess` (`tok` = match token; a loaded save gets a new one) and `gcap`. Wait until after **P** before writing goals for the player's starting faction (earlier writes are `rejected faction`).
3. Find village entity `id` values from `mod.cmd log --raw` (`tgt` or `a` objects).
4. Publish from `ai-mod/`:
   - `mod.cmd goal set Harkonnen 1304 --priority high --expires 1200 [--match TOKEN]` (`--expires` is absolute game time; omit for whole match)
   - `mod.cmd goal clear Harkonnen`
   - `mod.cmd goal rules FACTION [--ban VICTIM[:UNTIL]]... [--base REV]` (replaces adviser `forbidDeclaration` list)
   - `mod.cmd goal request FACTION --match TOKEN --observed G --expires G [--kind KIND --action JSON]`
   - `mod.cmd goal play script.json` (`[{"at_real_s": 0, "update": {...}}, ...]`)
5. Inspect acknowledgments and effects: `mod.cmd log --raw --event gack --event gfx --event greq --event gcmd` (see [LOG-CONTRACT.md](LOG-CONTRACT.md) for all event fields and rejection codes).

**File & session discipline:** `work/goals.json` holds `{"updates": [...]}` with the latest update per `(faction, slot)` (`goal`, `rules`, `request`, `command`) and a hard 4,096-byte cap across all factions; `work/goals.state.json` tracks revisions. `goalfeed.publish` serializes writes under an OS lock (`work/goals.lock`) so multiple sidecars and `mod goal` never clobber one another (`tools/steer/stress_publish.py`). Unpinned updates persist across matches: `check-worm` and `check-lardah` rotate leftover `work/goals.json` to `goals.previous.json`; for manual matches, stop old publishers and back up unpinned goals before starting.

### Requests (v3)

One-shot exact actions in the per-faction `request` slot (`v: 3`, `op: "request"`), requiring `match` (`gsess` token), `observedGameS` (within `GOAL_STALE_MAX` 120 s of game time), `expiresGameS` (ahead of game time, ≤ `REQUEST_MAX_S` 600 s), `baseRevision`, rising `requestId`, and validated `action` (`goalspec.REQUEST_KINDS`). Code: `rules/goals.py`, `goalfeed.py`, `steer/requests.py`.

- **Capabilities (`gcap.rq`):** bit 0 = `proposeTrade` (`rules/tradegoods.py`), bit 1 = `allocateBallot` (`rules/ballotreq.py`), bit 2 = `probe` (`rules/goals.py`); mask `7` when all three are installed.
- **In-flight & idempotency:** One request per faction is in flight (`goals.state.json` queues up to `MAX_QUEUE`). Repeating `(requestId, action)` returns `duplicate`; changing action under the same id is `rejected changed`. Stages on `greq` only advance; expiry withdraws only future work without cancelling sent offers or treaties.
- **`allocateBallot`:** `{"kind": "allocateBallot", "council": N, "resolution": KIND, "choice": FACTION|yes|no, "votes": V, "maxInfluence": M}` (`council` = next closing council `n + 1`). Must be admitted before the council opens (`cnest why=soon` fires 270 s pre-open; sidecar `BallotMenu` offers entries until 60 s pre-open unless `--no-ballot-menu`). Blocked requests restore the live ballot and leave voting to the faction's objective. Unverified live: file polling while the council pauses game time, and exact per-vote Influence charge beyond free votes.
- **Live checks:** `probe` via `mod.cmd goal request FACTION --match TOKEN --observed G --expires G` (expect `greq` `attempt` → `settled`); `allocateBallot` on `pivot4` after `cnest why=soon` (expect `greq` `attempt`/`sent`/`settled` and matching `cnv`).

### Commands (v4)

Delegated commitments in the per-actor `command` slot (`v: 4`, `op: "command"`, game map `goalcmd`), released immediately on admission once the owning rule persists the commitment. Code: `tools/goalspec.py`, `tools/goalfeed.py`, `rules/goals.py`, `rules/councilpledge.py`, `rules/tradepledge.py`, `rules/peacepledge.py`, `tools/steer/interface.py`.

- **Envelope:** `match` (`gsess` token), `faction`, `revision`, `baseRevision`, `decisionId` (positive monotonic int), `policyRev`, `expectedRev`, `observedGameS`, `expiresGameS`, and validated `action` (`goalspec.check_command_action`).
- **Executors (`gcap.cmd`, mask `63` when all 6 are installed):**
  - `pledgeVote` (bit 1, `rules/councilpledge.py`): `{"kind":"pledgeVote","council":N,"resolution":KIND,"choice":{"faction":F}|{"support":bool}|{"abstain":true},"votes":V,"maxInfluence":M}` (`votes` positive multiple of 10, or 0 for `abstain`; `maxInfluence` caps the whole ballot).
  - `quoteTrade` (bit 2) & `commitTrade` (bit 4, `rules/tradepledge.py`): exact Normal resource quote (`peer`, `give`, `ask`, `direction`: `"send"` | `"receive"`, optional `style`/`treaties`) and 1-turn commitment (`quoteId` or canonical terms, optional `maxAttempts`).
  - `seekTruce` (bit 8), `keepPeace` (bit 16), & `reviseDecision` (bit 32, `rules/peacepledge.py`): Normal truce / peace protection (`peer`, `by`, `keepUntil`, `maxInfluence`, optional `standDown`/`strict`; or `peer`, `until`) and atomic revision/withdrawal (`id`, `expectedRevision`, `replacement` or `null`).
- **Publishing:** `mod.cmd goal` covers `set | clear | rules | request | play`; v4 commands are published programmatically via `goalfeed.command_update`, `Sidecar.publish_command`, `FactionInterface`, the chat panel, or the MCP server. Enforces the 4,096-byte file cap (`CapacityError` preserves prior state) and explicit `adopt_session` on new `gsess` tokens. Log rows (`gack`, `gcmd`, `cnplg`): [LOG-CONTRACT.md](LOG-CONTRACT.md).

**Polling, pause & save/load (`tools/goalcheck.ps1`):** The game re-reads `work/goals.json` when size or whole-second mtime changes (`goalfeed` advances mtime by ≥1 s per write); live ack latency is ≤`GOAL_POLL_T` game s (~0–0.7 real s at ×4). While paused (`Space`), polling stops until resume. Console `save` + `reload` loads in ~9 s paused; after `Space`, a new `gsess` token logs and unpinned updates are re-accepted. Rerun check on `wormtest`:
`mod.cmd match 7 *> C:\ct\w\gm.txt` alongside `pwsh -File tools\goalcheck.ps1 -MatchOut C:\ct\w\gm.txt`.

## Steered match (LLM sidecar, chat panel & MCP, `tools/steer/`)

An external process tails `game.log`, normalizes schema-declared integer fields (`steer/normalize.py`) across live, replay, and >4 MB backward catch-up, builds a per-faction digest (~0.6–1.5 KB, hard cap 4 KB), freezes menu snapshots before provider calls, and publishes capture goals, declaration rules, v3 requests, and v4 commands through `goalfeed` with explicit `adopt_session` on match changes. One steered faction per run (`--faction`); other factions are the control.

1. **Dry run over an archive** (writes nothing; run before every live match and to compare providers):
   `mod.cmd steer --faction Atreides --provider random --seed 1 --replay work\logs\X.log [--lines 5000] --digest-log C:\ct\w\d.jsonl`
   Prints JSON summary (events/game-hour, calls, digest bytes, accepted edits, guard rejections). Replay synthesizes `gack` with `--sim-latency` (default 30 game s).
2. **Live match** (start BEFORE the first AI tick, or pass `--from-start` to pin the `gsess` token; never launches/closes the game; exits on `--idle-exit` 600 real s, `--max-real-s`, or Ctrl-C):
   - `mod.cmd steer --faction Atreides --provider random --seed 1 --live` (noise control)
   - `mod.cmd steer --faction Atreides --provider claude --live` (requires `ANTHROPIC_API_KEY` or `ant auth login`; default `--model claude-opus-5-5`, cheaper `--model claude-sonnet-5-5`; Anthropic SDK imported only for `claude`)
   - `--provider none --live` (builds digests and counts triggers without writing goals)
3. **Outputs:** stdout JSON report, `work/steer/<faction>-<provider>-<time>.ledger.jsonl` (each decision, trigger, expected metric, review time, `hit`/`miss`), and optional `--digest-log`.
4. **Private skirmish chat panel (`--chat-port`, `tools/steer/chat_panel.py`):** Add `--chat-port 8765 [--local-faction Fremen] [--persona honorable|opportunist|pragmatic|ruthless] [--spectator]` to `--live` to serve a localhost-only (`127.0.0.1`) HTML+JSON panel backed by `DialogueCoordinator`, `FactionInterface`, and `steer/personas.py`. Speaker identity and `HostPermissions` are bound server-side; `--spectator` or human takeover returns HTTP 403 on `POST /api/message` with zero mutation.
5. **Local MCP server (`tools/steer/mcp_server.py`):** Pure-stdlib stdio JSON-RPC 2.0 server exposing the 11 faction-scoped `FactionInterface` operations (`readPair`, `quoteTrade`, `commitTrade`, `seekTruce`, `keepPeace`, `readCouncil`, `pledgeVote`, `readCommitments`, `reviseDecision`, `getResult`, `reply`) with explicit JSON schemas and `SeatControllerLock` (one controller per seat; late replies rejected with `controller_replaced`):
   `.venv\Scripts\python.exe tools\steer\mcp_server.py --faction Harkonnen [--match TOKEN] [--spectator] [--controller-id ID]`

- **Sidecar guards** (`--dwell`, `--window`, `--stale-s`, `--budget-goal`, `--budget-rule` override defaults): digest freshness, valid `expect`, target present in digest, no edit while goal progresses (lifted by P0 event), named trigger, 180 s dwell, 600 s cooldown before returning to a dropped target, 2 goal edits per 600 s, 900 s lock after two consecutive misses (`clear`/`noop` are free; game `gack` rejections record `game:<why>`). Complete log batches are read before proposing edits; `dstat` signals war/peace (refused offers/declarations do not); newer capture revisions invalidate pending capture edits independently of rules revisions.
- **Adviser rules (`op: "rules"`):** Digest exposes `rules` (`rev`, `victims` with `bthreat` in last 900 s, `items` with `src=adv` editable / `src=scn` read-only, `max`, `budget.rleft`). Sidecar enforces 3 rule changes per 600 s (inside the 4-edit total), `--no-rules` disables the menu.
- **Scripted adviser check (`roleplay_adviser`):** Install `mod.cmd testbed on --scenario roleplay_adviser`, launch via Steam, and before tick 1 run:
  `mod.cmd steer --faction Atreides --provider scripted --plan testbed\steer_plans\roleplay_adviser.json --heartbeat 120 --live`
  Expect 3 accepted `gack` (`rules`), 1 sidecar `rule` refusal (scenario rule), 2 forced game refusals (`game:stale`, `game:rule`; `forced_rule_edits: 2`), `rpon`/`rpoff` `src=adv` for Fremen, and untouched `rpon` `src=scn` for Harkonnen.

## Benchmark

> **Never benchmark against vanilla AI to judge AI quality.** Evaluate play from first-principles Dune: Spice Wars mechanics (`work/data.effective.cdb`) and optimal play across matched live runs. `VANILLA_FACTIONS` (`--vanilla` / `mixed` / `focal`) exists only to verify mixed-play isolation and compatibility, not as a quality bar.

Use `tools/bench.py` for matrices and paired summaries, and `tools/benchmetrics.py LOG` for single-match metrics. Each `prep` writes `bench_run.json`; serialize runs on one installation and keep boosted starts separate from ordinary starts.

| Scenario | Start | Game min | Real min (+4 overhead) |
|---|---|---|---|
| `bench-normal` | Vanilla `faction.startResources` (Solari 1000, Plascrete 500, Manpower 160, Authority 60, Influence 50 except Fremen 0) + Insane difficulty bonus on AI seats (+1000 Solari, +400 Plascrete; human slot gets none), start units only, no grants/wars/L | 90 | 19.6 |
| `bench-late` | Same normal start, long match reaching unboosted late-game base-kill phases (optional per-run `late_boost_min` presses `late.json`'s L) | 150 | 32.6 |
| `bench-enabled` | `bench-normal` start with `allowVictories` Hegemony, Political, Economy (`bench.py new NAME --tier enabled`); ends at first real `win blk=0` or cap | 90 (cap) | 19.6 |
| `bench-late-adv` | Equal advanced start (`fast.json` stockpiles and armies), no grants/wars/L; compare only with itself | 90 | 19.6 |

Compare runs at a common game time (default rounds the shortest finished run down to 5 min; pass `--horizon` explicitly across revisions). Keep data pack, game build, speed, and rendering identical across arms. Note: the 130-cell testbed differs from standard skirmish, non-slot AI uses Insane while the human slot reads Medium after `ai true`, and only `bench-enabled` enables non-supremacy victories.

**Controls:** `bench.py` sets `seed N` in the O macro (fixes geography/villages, not combat/AI RNG; use `--reps 2` to measure repeat spread). `rotation` (0–3) rotates `factions` left while `humanSlot` stays 1 (`report` drops the slot seat unless `--include-slot`; `focal` keeps it). Each run records `seat` (first army positions at `g < 2`). One matrix equals one build; compare revisions by running identical matrices at two git revisions.

**Outcomes & arms (`tools/matchoutcome.py`):**
- **Category (from `win` row only):** `win` (`blk=0`, known winner: reward 1 winner / 0 rivals), `milestone` (`blk=1`, review cut at row, no reward), `censored` (`timeout`/`missing_hook`/`truncated`/`unknown_winner`/`unknown_stop`: null reward). `benchmetrics` `alive`/`place`/`top`/`won` are snapshot diagnostics, not verified outcomes.
- **Launch binding:** `testbed on` + `mod match` + `mod log` bind resolved scenario, git revision/dirty state, pack/boot hashes, and stop reason into `.meta.json`; `bench.py finish` flags mismatches (`LAUNCH DIFFERS`). Engine-enabled routes come from the launch scenario, not `vplan.en`.
- **Arms:** `base` (all 4 on mod — studies interaction/balance), `mixed` (`--vanilla`: index 0 on vanilla), `focal` (`--focal`: 1 mod seat in human slot vs 3 Insane vanilla seats — carries the Medium-slot handicap). `--game-min N` sets the per-run cap.
- **Tally:** `python tools/matchoutcome.py LOG... [--tally] [--json]` deduplicates by SHA-256 and counts categories, censor reasons, and damage flags per revision.

**Running a comparison (from `ai-mod/`):**
1. `tools/bench.py new NAME --tier pilot --vanilla [--interleave]` (tiers: `pilot` 1 seed, `standard` 3 seeds, `late` 2 seeds, `enabled`).
2. `tools/bench.py plan NAME --limit 2 [--run]` previews or executes pending runs.
3. `tools/bench.py status NAME` and `tools/bench.py report NAME --a base --b mixed [--ctrl] [--horizon MIN]`.
4. For revision comparisons, run identically configured matrices at both revisions and use `tools/bench.py compare MAT_A MAT_B`.

**Metrics per faction (`tools/benchmetrics.py`):**
- **Activity & Territory:** `alive` (`snap` within 90 s of end), `place`/`top`/`won` (diagnostic only); villages at 10/20/30/45/60/90/120 min, peak, village-minutes, gained, lost, lost-to-enemy, retention (`end / peak`).
- **Economy:** `soln` (net Solari/day: mean from 5 min, last 6 days, slope/hour, checkpoints), structures, army cap `cp`.
- **Casualties:** `odead` order removals (see [LOG-CONTRACT.md](LOG-CONTRACT.md); off-order deaths can be missing; compare observed losses, end strength, and worm deaths separately).
- **Objectives:** siege launches, ends, cancellations, completion (`Success / ended`), `siege_base_kills` (verify base life/elimination independently since direct campaign commands bypass Raze orders).
- **Responsiveness:** enemy Military siege on our village (grouped within 120 s) → our first Defense/ArmyFight within 300 or first `fight` within 300 (window `-60..+600 s`, unanswered = 600 s; dropped if <600 s remain).

**Aggregation:** Paired by `(scenario, seed, rotation, faction)` for arm B vs A (`--ctrl`: `(scenario, seed, faction)`). Reports pair count, means, mean diff, 95% bootstrap CI, sign-flip p-value, and pairs needed for 80% power (`noise` = CI includes 0 and `p >= 0.1`; <5 pairs = no verdict). Factions in one match interact, so treat intervals as descriptive, inspect by seed/match, and report repeat spread.

## Check cost (offline check: unit suite, bcheck, lifecycle)

- `tools/bcheck.py --scenario NAME` loads the scenario overlay, switches, and roleplay rules and lints the emitted AI functions (live play still requires `testbed on` + Steam).
- `python tools/namecheck.py [files]` (~2 s, no boot): resolves F405 star-import names against actual exports and flags undefined names before build.
- `python tools/check_test_policy.py` (<1 s, no boot): enforces README "Testing Policy" — blocks any new `test_*.py` importing `campaign_probe`, importing `rules.*`, or reading `tools/rules/*.py` source text. Do not add unit tests for AI rules, heuristics, or thresholds; use `bcheck.py`/`namecheck.py` for bytecode validity and live matches (`mod match`) to evaluate AI play. Existing `campaign_probe` tests are frozen allowlisted legacy/contract checks.
- **Build timings:** `boot.load` (~8–12 s, ~1.1 GB RAM) + `inject.apply` (~12–15 s) + lint (~3 s). Measured: both-boot `bcheck` ~52 s (`VANILLA_FACTIONS` subprocess ~53 s), suite ~80 s/boot, lifecycle ~47 s.
- **Shared test caches:** `test_bcheck.py` reuses `Probe.shared()` (built with `FB.TRACK_SRC`), `campaign_probe.pristine()` caches one unbuilt vanilla parse. The suite runs on `hlboot.dat` (`AIMOD_TEST_BOOT=hlbootdx.dat` switches); `bcheck.py --boot hlbootdx.dat` covers the DX boot, and `bcheck.py --boot hlboot.dat` under `AIMOD_SWITCHES` covers gated sites. `C:\ct\w\check3.sh` runs suite + DX bcheck + `VANILLA_FACTIONS` bcheck + tools + lifecycle (~170 s, 5 parses).

## Measuring

**Real-time cost profiling (`cost`, `rules/cost.py`):** Each instrumented entry reads `$Const.get_appTime` into per-slot f64 globals (zero allocation per call) and emits one `cost` row every 60 game s with `{s, us, n}` per active section, then zeroes them:
- Disjoint top-level slots: `vanilla.updateBlockers`, `aware.scan`, `tick` (whole chain), `obs.<event>` (ai-log observer excluding vanilla call).
- Nested/inclusive slots: per-rule chain entries (`hunt.build_hunt`, ...), `log` (full `aimod_log` format + write + flush), `redir.<fn>` (rule wrapper incl. vanilla), `vanilla.<Class.fn>` (`redir.X - vanilla.X` = our overhead), `hook.<query>` (`unsafe`/`threat*`/`own`).
- `mod log` prints the top sections by total ms and share of real time overall and in the final third (`logfeedback.cost_summary`; `--json` key `cost`). `tick + obs.* + aware.scan` over real time isolates our code's share from vanilla/engine slowdowns. Disable with `"switches": {"COST_LOG": false}`.

**Evaluation discipline:** Before comparing runs, fix the target outcome, time horizon, and cost metric. Record health, coverage, and config mismatches (`pilotcheck.py`). Respect session boundaries and deduplicate terminal events. Trace individual failures on a fixed scenario (`lardah`, `killplan`, `closerace`, `pivot4`, `choamcouncil`) and validate improvements across matched seeds (`bench.py`).

**Victory-route & race checks:**
- Use `allowVictories` explicitly when testing route selection: with all three victories blocked (testbed default), `rules/bkill.py` `_routes_enabled` falls back to `vplan.en = 7` (all three on).
- On `closerace` (`allowVictories: ["Hegemony"]`, two factions both past `LATE_HEG` 20k after L): confirm `vplan.en = 1`, `bthreat.rt` never `choam`/`gov`, `cnest.lim = off`, zero `cnobj`/`cnact` or `chbuy m=route|bid`, `vheg.td` hitting 0 on tax ticks (g1530, g2280, g3030), and two-racer crowning (`bkill act=leader` + `rival`) without rapid leader flipping (`OVERTAKE_K`) or `<120 s` `rival`/`rival_off` churn.
- On `choamlead` / `choamlead-cd` (`Economy`): confirm `vplan` `disrupt` (`lim=money`) vs `deny` (`lim=cd|pool`) and `cnobj dilute` when `CHOAMDilution` reaches the agenda.
- On `govlead` / `govopen` / `govhold` (`Political`): confirm `cnest el=1` / `hold`, `cnobj pursue` / `hold` / `deny`, and `cnact` invest/vote/block behavior. For all `vplan`/`vheg`/`choam`/`cn*` field codes, see [LOG-CONTRACT.md](LOG-CONTRACT.md).

## Revision comparison and autonomous strategy release gate (`tools/revcompare.py`)

**Release gate criteria:** With no external process, sidecar, goals file, or log reader running, verify the opening scenario (a rival nears a win; a truce with a second rival buys time to intervene) through a truce or refusal, a changed deadline, and continued independent activity. Compare target retention, missed opportunities, losses, and time to the next scoring event against the previous revision with `tools/revcompare.py` over several seeds per revision (a single pair only shows direction). Stop adding abstractions if decisions are unchanged. Use normal resources and enabled victories for win claims (`bench-normal` disables non-supremacy victories, so use `bench-enabled` / `normal` for win claims and focused scenarios for deadline accuracy, lost territory, failed taxes, and parallel progress). Claim stronger play only when comparable match outcomes support it.

**Usage:** `.venv\Scripts\python.exe -B tools\revcompare.py OLD.log NEW.log` (~20 s for two 50 MB logs). Reports per AI faction (factions with `snap` rows) and summed, normalized per game hour (`g`):
- **Retention:** `afocus` ended `gone`/`done` over all ended (`late`/`swap` = abandoned), `strike` `done`, `strat` drop `done`, ArmySiege `end` `Success`.
- **Missed opportunities:** `pdec` `blocked`/`wait`, `chbuy` `price`/`budget`/`refused`, `disc` refusals, `raid` `refuse`, `afocus` drop `gone`, `strike` `ran`/`weak`, `strat` drop `weak`/`slow`.
- **Losses & tempo:** `odead` armies, `snap.structs` drops, Annex `Success` captures/h (mean s between, s to first), `vheg.h` gained/h.
- **Decision overlap:** sum of per-hour minima / maxima across `DECISION_KINDS` (`100%` = identical), followed by the largest per-hour deltas.
- **Caveats:** Offline two-log comparison only — matches differ in seed and seating, so only large same-direction shifts across seeds are meaningful; `structs` mixes built and captured structures; focus churn (`re-set same tgt`) is a defect signal, not a score.
