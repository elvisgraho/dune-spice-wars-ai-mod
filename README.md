# Dune: Spice Wars AI mod

Better skirmish AI, with combat first: engagement, retreat, targeting and army cohesion, then economy and diplomacy.
AI rules run through the testbed patch. The data pack can also be installed separately.
Pinned game build: 26892463, game version 2.2.8.33028.

Read [progress.md](progress.md) for current work. Before changing AI behavior, read
[AI-POLICY.md](docs/AI-POLICY.md). It is binding: use the shared world model, battle forecast (`rules/forecast.py`),
task claims (`rules/tasks.py`) and value model (`rules/value.py`) instead of private measures.

## Start and inspect a match

Run from the game directory:

```powershell
powershell -ExecutionPolicy Bypass -File ai-mod\setup.ps1
ai-mod\mod.cmd testbed on raze
ai-mod\mod.cmd match 20
ai-mod\mod.cmd log
```

Close the game before installation or removal. For manual play, `mod.cmd launch` starts through Steam;
press O in the main menu, then P in game. Tab takes control of a faction and can disable its AI; press P to restore it.

- [CHEATSHEET.md](docs/CHEATSHEET.md): commands, hotkeys and console reference.
- [TESTBED.md](docs/TESTBED.md): scenarios, unattended matches and log/export formats.
- [REVERSING.md](docs/REVERSING.md): verified engine facts, hook points and function identities.
- [AI-POLICY.md](docs/AI-POLICY.md): rule behavior, priorities and thresholds.
- [LOG-CONTRACT.md](docs/LOG-CONTRACT.md): the declared log rows.
- [strategy/GENERAL.md](docs/strategy/GENERAL.md) and the faction files: game knowledge;
  [DOCTRINE.md](docs/strategy/DOCTRINE.md) and [ARMORY-OPS.md](docs/strategy/ARMORY-OPS.md): unit and gear tables read
  by `rules/doctrine.py`; [CANDIDATES.md](docs/strategy/CANDIDATES.md): ideas that need log evidence first.

### Where built designs live (their plan docs are deleted; git history has them)

- Forecast, claims, value model, task board (shadow, `BOARD_LIVE = ()`): `rules/forecast.py`, `tasks.py`, `value.py`,
  `board.py`; policy in AI-POLICY "Task claims".
- Base-kill threat table, coalition and campaign: `rules/bkill.py`, `rules/bkcamp/`, `rules/bkstate.py`; AI-POLICY
  "Base-kill campaign". Kit strike and rotation: `bkcamp/`, `rotate.py`. Vanilla's base-attack path and the kill
  arithmetic: REVERSING.
- Operations takeover (fog of war `intel.py`, `ops.py`, `opsbrain/`): AI-POLICY "Operations"; facts in REVERSING.
- Worm flee, escape evaluator, rides: `rules/worm.py`, `rules/ride.py`; AI-POLICY "Worms", "Worm rides".
- Mission ownership, command funnel (`dstop`), goals transport and weights: `rules/commands.py`, `claim.py`,
  `rules/goals.py`, `tools/goalfeed.py`; TESTBED "Goal transport".
- LLM steering sidecar: `tools/steer/` (TESTBED "Steered match"). Fast testing keys `speed`, `noRender3d`: TESTBED.
  Mixed play with vanilla AIs: `VANILLA_FACTIONS`, `rules/vgate.py`. Mod compatibility: `rules/opsbrain/kinds.py`,
  `pack_check` in `tools/mod.py`.

## Change and verify AI behavior

1. Reproduce a weakness in the testbed. Press L to mark an incident and inspect it with `mod log`.
2. Check the policy and architecture, then locate code with `mod find` and `mod dec`.
   Read existing findings before researching the same path again.
3. Prefer `patches/data.json` when data can express the change. Put code rules under `tools/rules/`
   and wire them through `tools/behave.py`.
4. Run `.venv\Scripts\python.exe tools\bcheck.py`; it must report zero issues.
   Review new findings before changing `tools/bcheck_baseline.txt`.
   It checks the one build players get. There are no behavior switches (user, 2026-12-16): a change is written as the
   behavior itself, a live match judges it, and git reverts it. A scenario's `"switches"` key holds config values
   only (`VANILLA_FACTIONS`, docs/TESTBED.md).
5. Rebuild with `mod.cmd testbed on`, run through Steam, and check health plus the intended behavioral metric.
   A direct `D4X.exe` launch is not a valid test of patched boot files.
6. For a data-pack release, run `testbed off`, then `install`.

### What offline tests may check

Offline tests (`tools/test_*.py`) guard against breakage. They never judge how well the AI plays. A test that
pins an AI choice locks the bot at its current level: every improvement then fails a test and gets bent back
toward the old behavior. Judge play only in live matches (`razecheck`, `mod log`, archives), against a baseline.

- Test that the emitted code doesn't trap or crash, calls vanilla exactly once where it wraps it, keeps no dead
  army or leaked claim, and writes rows the log reader accepts. One smoke per new emitted section is enough.
  Never compare a build with and without a behavior: there is no such pair. Test tooling: installs, hashes, parsers, archives, graders not crashing.
- Don't test which target, army or village a rule picks. Don't test a radius, bar or weight at its boundary
  (249 vs 251), which `why` or phase a row reports, a grader's pass/fail cutoff, or exact row text.
- A tuning change that breaks a test means the test was wrong. Delete or loosen it in the same change. Don't
  bend the change to keep the old number.
- When a rule has no other test, keep one smoke test that runs its emitted code over a plain fixture and checks
  only that it reaches its end.

Patch code by function name and expected instruction, never by a function ID shared between boot files.
Both `hlboot.dat` and `hlbootdx.dat` must patch and re-parse. Keep CastleDB row order and IDs unchanged;
resolve constants by name. Use `mod.cmd` for installed game files; it checks hashes and keeps backups.
Game updates require `verify`, a locator review and an updated `baseline.json`.
Do not play online with the testbed installed.

## Engine and installation boundaries

- Haxe compiles to HashLink bytecode. Names and source lines survive; crashlink round-trips the boot files.
  The anti-piracy hash does not cover those files.
- Packs load as `res.compressed.pak`, then numbered packs up to the first gap. A later `data.cdb` replaces the
  whole table set. Constant `Count` must remain at its compiled index, 1310 for this pinned build.
- Our installer takes the last pack slot, merges the last other mod's data into `work/data.effective.cdb`, and
  preserves conflicting values changed by that mod with a warning. `aimod.json` identifies our pack. Another
  version's data or externally patched boot files are refused; uninstall closes pack-number gaps.
- `prefs.sav` is Haxe-serialized and rewritten on exit. `tools/hxser.py` implements its checksum,
  `sha1(d+sha1(d+"s*al!t"))[4:36]`; edit only while the game is closed.

## Code structure and refactor checks

| Location | Responsibility |
|---|---|
| `tools/mod.py`, `tools/match.ps1` | Installation, CLI and unattended matches |
| `tools/boot.py`, `tools/inject.py`, `tools/aware.py` | Bytecode patches, diagnostic wrappers and world scan |
| `tools/behave.py`, `tools/rules/` | Rule wiring and behavior emitters |
| `rules/common.py`, `thresholds.py`, `game_data.py` | Bytecode helpers/build state, shared tuning and CastleDB access |
| `rules/world.py`, `forecast.py`, `tasks.py`, `value.py`, `board.py` | Shared queries, forecasts, claims, values and task ranking |
| `rules/commands.py` | Shared movement, entity actions, accepted move holds and command diagnostics |
| `rules/heal/`, `hunt/`, `annex/`, `opsbrain/`, `bkcamp/` | Rule packages split by responsibility |
| `tools/goalspec.py`, `goalfeed.py`, `rules/goals.py`, `goalcheck.ps1` | Goal file contract, its writer, the read-only game hook and its pause / save-load live check |
| `tools/aireport.py`, `logfeedback.py`, `logdata.py`, `logarchive.py`, `scorecard.py`, `razecheck.py` | Reports, validation, export and archives |
| `tools/logschema.py` | The log contract: every AIMOD row declared at build time ([docs/LOG-CONTRACT.md](docs/LOG-CONTRACT.md)) |
| `patches/`, `testbed/`, `validation/` | Patch definitions, scenarios and evidence records |
| `.venv/`, `work/`, `dist/`, `backup/` | Generated files, ignored by Git |

A rule module has one concern and stays within 1,300 lines. Thresholds need names and a short reason;
shared values live in `rules/thresholds.py`, re-exported by `rules/common.py`.
Import package helpers from their owning modules. Shared support depends in one direction:
`common` -> `thresholds` -> `game_data`. `common` owns mutable emitter state; `game_data` owns `_DB`.
Module docstrings explain the failure a rule fixes; REVERSING holds its hook points.
`RULE_LOG_GROUP` preserves diagnostic identities across file moves while source maps retain physical paths.

A pure refactor must produce byte-identical boot files. From `ai-mod/`, save a fresh baseline before editing:

```powershell
.venv\Scripts\python.exe tools\bhash.py --save work\refactor-before.json
.venv\Scripts\python.exe tools\check_rule_size.py
.venv\Scripts\python.exe tools\bhash.py --check work\refactor-before.json
.venv\Scripts\python.exe tools\bcheck.py
```

`bhash` fixes `PYTHONHASHSEED=0`, refuses to overwrite a baseline, and fails if either boot's hash or size changes.
Tool regression tests run with `.venv\Scripts\python.exe -m unittest discover -s tools -p 'test_*.py'`.
Smoke tests run each emitted rule section over plain engine fixtures and check only that it reaches its end
(`tools/campaign_probe.py`, `tools/test_emitted_sections_run.py`). `$env:AIMOD_TEST_BOOT='hlbootdx.dat'` selects the
DirectX boot for that targeted test module; the default is `hlboot.dat`.
Each probe build of a boot file holds about 1.1 GB. Every test class that builds in `setUpClass` drops the build in
`tearDownClass` (`tools/test_suite_memory.py` fails without that), `common.GLOBALS` holds the code weakly,
`inject.forget` drops the call-site caches, and `boot.load` collects released builds (they sit in reference cycles)
before parsing another. One `discover` now stays at 1.1 GB and peaks at 2.2 GB in the escape tests' threshold builds;
it held 6-7 GB before. Run the full suite for one boot file at a time, never two runs at once; for a change, run its
test modules.
A build is ~4 s to parse the boot and ~13 s to emit the rules. Test classes on the default build share one per process
(`Probe.shared()`, each caller gets fresh maps, handlers and logs); only a patched threshold or the wormtest
scenario (`Probe.worm()`) builds its own (6 builds per run). The probe captures builder locals with `sys.monitoring`, not
`sys.setprofile`, which made each build 13 -> 22 s. The suite went from ~6 min to ~3 min per boot (2026-12-15:
171 s hlboot, 185 s hlbootdx, peak 2.16 GB); half of what is left is the escape tests' four threshold builds.

## Documentation rule (mandatory)

Docs describe the current state. Keep match narratives and completed implementation steps out of active references.

- README owns orientation and workflow; CHEATSHEET owns command lookup; TESTBED owns testing and logging.
  AI-POLICY owns behavior; REVERSING owns code facts. Link to the owner instead of copying its catalog.
- `progress.md` owns current checks, unresolved issues and next work. Keep evidence only where it justifies an open
  issue. Remove passed checks; after three matches without coverage, trigger the case deliberately or drop the check.
- Mark unverified behavior explicitly. Update findings in the same session. Keep ruled-out approaches terse so
  later work does not repeat them.
- Done items are deleted, not annotated. A plan doc whose design is built is deleted in the same change; one line in
  the README "Where built designs live" list says where the code is. Git holds the history; no archive files.
