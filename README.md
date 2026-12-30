# Dune: Spice Wars AI mod

Better skirmish AI, with combat first: engagement, retreat, targeting and army cohesion, then economy and diplomacy.
AI rules run through the testbed patch. The data pack can also be installed separately.
Pinned game build: 26892463, game version 2.2.8.33028.

Start with [current work](progress.md) and [AI design policy](docs/AI-POLICY.md). Follow the relevant
decision from the engine hook to the result. Check [game mechanics](docs/strategy/GENERAL.md) and the
affected faction's notes. Tuning lives in code. Keep proposed strategies separate from shipped behavior.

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
- [AI-POLICY.md](docs/AI-POLICY.md) explains decision ownership, current behavior and known limits.
- [LOG-CONTRACT.md](docs/LOG-CONTRACT.md): the declared log rows.
- [STRATEGY-FEEDBACK.md](docs/STRATEGY-FEEDBACK.md): remaining unbuilt review joins, sparse instrumentation, and post-pilot win model.
- [AUTONOMOUS-DIPLOMACY.md](docs/AUTONOMOUS-DIPLOMACY.md): remaining unbuilt local trade terms/valuation and live checks.
- [strategy/GENERAL.md](docs/strategy/GENERAL.md) and the faction files: game knowledge;
  [DOCTRINE.md](docs/strategy/DOCTRINE.md) and [ARMORY-OPS.md](docs/strategy/ARMORY-OPS.md): unit and gear tables read
  by `rules/doctrine.py`; [CANDIDATES.md](docs/strategy/CANDIDATES.md): ideas that need log evidence first.

### Where built designs live (their plan docs are deleted; git history has them)

- Forecast, claims, value model, task board (shadow, `BOARD_LIVE = ()`): `rules/forecast.py`, `tasks.py`, `value.py`,
  `board.py`; policy in AI-POLICY "Task claims".
- Base-kill threat table, coalition and campaign: `rules/bkill.py`, `rules/bkcamp/`, `rules/bkstate.py`; AI-POLICY
  "Base-kill campaign". Kit strike and rotation: `bkcamp/`, `rotate.py`. Vanilla's base-attack path and the kill
  arithmetic: REVERSING.
- Operations takeover and cast timing live in `rules/ops.py` and `rules/opsbrain/`. Visibility lives in `rules/intel.py`.
- Worm escapes and rides live in `rules/worm.py` and `rules/ride.py`. See AI-POLICY under field decisions.
- Mission ownership, command funnel (`dstop`), goals transport and weights: `rules/commands.py`, `claim.py`,
  `rules/goals.py`, `tools/goalfeed.py`; TESTBED "Goal transport".
- Delegated steering (v4 voting/trade/peace commands, sidecar, private skirmish chat panel, and local MCP server): `tools/goalspec.py`, `tools/goalfeed.py`, `tools/steer/`, `rules/goals.py`, `rules/councilpledge.py`, `rules/tradepledge.py`, `rules/peacepledge.py` (policy in AI-POLICY, usage in TESTBED "Commands (v4)" / "Steered match"). Fast testing key `speed`: TESTBED.
  Mixed play with vanilla AIs: `VANILLA_FACTIONS`, `rules/vgate.py`. Mod compatibility: `rules/opsbrain/kinds.py`,
  `pack_check` in `tools/mod.py`.
- Capture eligibility, CHOAM thresholds/pricing, visibility separation, order-linked siege forecasts, defense diversion, and coalition `vstrike`/`muster`: `rules/annex/eligibility.py`, `rules/choam.py`, `rules/chstake.py`, `rules/hegfinish.py`, `rules/cost.py`, `rules/forecast.py`, `rules/sdiag.py`, `rules/heal/defdiv.py`, `rules/bkcamp/vstrike.py`, `rules/bkcamp/muster.py`, `tools/bench.py`, `tools/pilotcheck.py`.
- March membership, contact leave, and group focus: `rules/bkstate.py`, `rules/leave.py`, `rules/focus.py` (AI-POLICY "March membership", "Contact on the march", "Group focus").
- Autonomous trading, council observation, and v3 requests: `rules/trade.py`, `rules/tradegoods.py`, `rules/council.py`, `rules/cgwar.py`, `rules/ballotreq.py`, `tools/tradeledger.py`, `tools/steer/menus.py`, `tools/steer/requests.py`.
- Four-player strategy review, economy/assassination joins, and decision records: `tools/matchoutcome.py`, `tools/strategyreview.py`, `tools/strategypush.py`, `tools/strategypairs.py`, `tools/strategyagg.py`, `tools/strategyexp.py`, `tools/econjoin.py`, `tools/ownership_report.py`, `rules/opsbrain/assassin.py`.
- Shared facts & helper ownership: `tools/combatreview.py` (v5 authoritative `incidents_by_faction` + opening fact recovery), `rules/orders._order_stop_check`, `goalspec.COMMAND_CAP_BITS` + `rules/goals.command_handlers`, `rules/heal/` decoupled from `rules/bkcamp/` via `rules/common.py` (`_take`/`_give`) and `rules/thresholds.py` (`BC_DR_AT`/`BC_FF_GO_T`), `rules/annexstamp.py` (`stamp_reserve`/`auth_bound`) + `rules/annex/hold.denial_hold`, `rules/ballotviews._pick_choice` + `rules/councilsteer._first_choice`.
- Combat outcome instrumentation & pre-selector opening observer: `rules/combatobs.py`, `rules/openobs.py`, `tools/combatreview.py`.
- [Faction rules](tools/rules/factions/) group house mechanics by directory. Start with [councilor keys and passives](tools/rules/factions/common.py), [agent priorities and mission loadouts](tools/rules/factions/espionage.py), or [research plans](tools/rules/factions/research.py). [Harkonnen](tools/rules/factions/harkonnen/) owns Oppression, Piter's Intel discounts, Instill Fear raids, Office of Order scoring, combat missions and siege rotation.
- Adaptive research across all seven factions: `tools/rules/research/` (`catalog.py`, `defend.py`, `obs.py`, `producers.py`, `select.py`, `state.py`).
- Shared directed-pair war readiness and buyer-scoped CHOAM budgeting: `rules/warready.py`, `rules/chbudget.py`.
- Executable early pressure, 20-day incremental opportunity-cost valuation, and proactive 1-by-1 base-kill targeting: `rules/pressmode.py`, `rules/oppcost.py`, `rules/vproact.py` (with per-faction `sfail`/`rlaunch` isolation and `rules/stratlevers.py`).
- Ship and frigate tactical AI across all seven factions: `rules/shipbrain/` (`__init__.py`, `abilities.py`, `altar.py`, `survival.py`).
- Ground deployable unit controller (Corrino Artillery, Vernius Repair Stations, Fremen AA Mobile Turrets) and Corrino dual-mode Imperial Base drop: `rules/deployunits.py`, `rules/deploybase.py`, `rules/deploybase_mode.py`.

## Change and verify AI behavior

1. State the outcome to improve and one cost to watch. Start from a reported incident, an existing archive,
   a reproducible code defect or a requested capability. Use a focused scenario when the relevant case is missing.
   Check the scenario's key bindings before using L. It can change the match.
2. Identify the first failed decision and the owner responsible. Read the current emitter and its callers.
   Use `mod find`, `mod dec`, `mod callers` and `mod uses` (who calls X, who reads/writes a field, uses a string or global, from the bytecode ops) for unresolved engine behavior. Check [REVERSING](docs/REVERSING.md) first.
3. Edit `patches/data.json` only for a verified data reader and an intended global effect. Per-faction rules
   belong in `tools/rules/` with wiring in `tools/behave.py`. Check mixed play and unknown mod content.
4. Run `.venv\Scripts\python.exe tools\bcheck.py`; it must report zero issues.
   Review new findings before changing `tools/bcheck_baseline.txt`.
   There is one shipped behavior. Compare revisions using equivalent scenarios. Do not introduce behavior
   switches. Scenario `switches` is for configuration such as `VANILLA_FACTIONS`.
5. Rebuild with `mod.cmd testbed on`, run through Steam, and check health plus the intended behavioral metric.
   A direct `D4X.exe` launch is not a valid test of patched boot files.
6. For a data-pack release, run `testbed off`, then `install`.

### Testing Policy (enforced by `tools/check_test_policy.py`)

- **Do NOT add new `test_*.py` files for AI rules, strategies, heuristics, thresholds, or new emitted sections.**
  Bytecode and section correctness across both boots (`hlboot.dat` & `hlbootdx.dat`) is verified automatically
  by `tools/bcheck.py` and `tools/namecheck.py`.
- **Live matches (`mod.cmd match`) are the ONLY judge of AI play.** Never write fake-engine / `campaign_probe`
  simulations, mock unit/faction fixtures, or source-text/constant-pinning tests for AI behavior.
- **Never benchmark against vanilla AI.** Evaluate play from first-principles Dune: Spice Wars mechanics
  (`work/data.effective.cdb`) and optimal play.
- **What tests ARE allowed:** Pure tooling/compiler/log-parser/harness infrastructure (`bcheck`, `bhash`,
  `namecheck`, `logdata`, `combatreview`, `scenario_config`, etc.) and hard engine-safety /
  `VANILLA_FACTIONS` isolation contracts. If an existing test blocks a better AI behavior, delete or fix
  the test — never weaken the AI to satisfy a test.
- **Enforced in code by `tools/check_test_policy.py`** (no boot, <1 s): blocks any new `test_*.py` importing
  `campaign_probe`, importing `rules.*`, or reading `tools/rules/*.py` source text. For a documentation-only
  change, review the referenced code, links and diff; editing parsed doctrine or gear tables counts as a
  behavior change.

Bytecode invariants enforced automatically by `tools/bcheck.py`:
- **Enum constructors (bcheck rule `enum`, never baselined):** An emitted `MakeEnum` must give exactly the
  construct's parameter count; a wrong count crashes D4X.exe at load.
- **Argument types (bcheck rule `argtype`):** HashLink moves a call argument into the callee's slot as it is; it
  converts nothing. A pointer argument must already have the parameter's layout: the same type, an obj of a
  subclass for a parent-class parameter, any vdynamic (obj, enum, fun, array, virtual, dynobj, Null<T>, Dyn) for a
  Dyn parameter (bytes, hl.Type, abstract and Ref need `ToDyn` first), a Virtual of the same field list for a
  Virtual parameter (an obj, dynobj or Dyn-typed register needs `ToVirtual`). A Dyn register into a class, enum, fun
  or Null<T> parameter is not judged (no op shows what it holds). `B.call` converts to a Virtual parameter itself;
  a hand-written `fb.op('CallN', ...)` does not. Covers Call0-4, CallN, CallMethod / CallThis (callee found by proto
  index up the super chain) and CallClosure on a fun-typed register. Accepted like `unassigned` in the baseline.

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
| `rules/armyclaims.py`, `crumbs.py`, `defend.py` | Army holds and claim tests, base-kill target reads; failure crumbs and the trap log; `aimod_defend` |
| `rules/commands.py` | Shared movement, entity actions, accepted move holds and command diagnostics |
| `rules/heal/`, `hunt/`, `annex/`, `opsbrain/`, `bkcamp/`, `research/`, `shipbrain/` | Rule packages split by responsibility |
| `tools/goalspec.py`, `goalfeed.py`, `rules/goals.py`, `goalcheck.ps1` | Goal file contract, its writer, the read-only game hook and its pause / save-load live check |
| `tools/aireport.py`, `logfeedback.py`, `logdata.py`, `logarchive.py`, `matchoutcome.py` (outcome category per session, launch record), `scorecard.py`, `razecheck.py` | Reports, validation, export and archives |
| `tools/logschema.py` | The log contract: every AIMOD row declared at build time ([docs/LOG-CONTRACT.md](docs/LOG-CONTRACT.md)) |
| `patches/`, `testbed/`, `validation/` | Patch definitions, scenarios and evidence records |
| `.venv/`, `work/`, `dist/`, `backup/` | Generated files, ignored by Git |

A rule module has one concern and stays within 1,300 lines. Thresholds need names and a short reason;
shared values live in `rules/thresholds.py`, re-exported by `rules/common.py`.
Import package helpers from their owning modules, and convert wildcard imports of `rules.common` to explicit
imports one domain concern at a time as files change (no mass rewrites). Split candidate observation, evaluation,
and dispatch inside existing packages as those areas change while preserving diagnostic module names.
Shared support depends in one direction: `common` -> `thresholds` -> `game_data`. `common` owns mutable emitter
state; `game_data` owns `_DB`.
Document ownership beside each new shared map (writer, key, perspective, validity, and release path); prefer an
existing owner and a short-lived result. Extract Python emitters before adding runtime calls, and check combined
frame depth when a runtime split is required.
Module docstrings explain the failure a rule fixes; REVERSING holds its hook points.
`RULE_LOG_GROUP` preserves diagnostic identities across file moves while source maps retain physical paths.

Record one hypothesis, competing explanation, metric, and harm to watch in `tools/strategyexp.py`, citing archives
and verdicts. Mark unexercised cases inconclusive and use a focused scenario; revert an isolated behavior change
when observed cost outweighs benefit while keeping useful diagnostics. Accept performance-only changes only when
equivalent-input behavior is preserved, both boots pass `bcheck` frame/chain checks, and matched runs improve live
`cost` rows without losing responsiveness.

A pure refactor must produce byte-identical boot files. From `ai-mod/`, save a fresh baseline before editing:

```powershell
.venv\Scripts\python.exe tools\bhash.py --save work\refactor-before.json
.venv\Scripts\python.exe tools\check_rule_size.py
.venv\Scripts\python.exe tools\check_test_policy.py
.venv\Scripts\python.exe tools\bhash.py --check work\refactor-before.json
.venv\Scripts\python.exe tools\bcheck.py
```

`bhash` fixes `PYTHONHASHSEED=0`, refuses to overwrite a baseline, and fails if either boot's hash or size changes.
Tool regression tests run with `.venv\Scripts\python.exe -m unittest discover -s tools -p 'test_*.py'`.
`tools/campaign_probe.py` and the existing allowlisted probe tests (`tools/test_emitted_sections_run.py`, etc.)
are frozen legacy/contract checks — do NOT add new `campaign_probe` or per-section test files (enforced by
`tools/check_test_policy.py`). `$env:AIMOD_TEST_BOOT='hlbootdx.dat'` selects the DirectX boot for that targeted
test module; the default is `hlboot.dat`.
Each probe build of a boot file holds about 1.1 GB (~4 s to parse, ~13 s to emit). Every test class that builds in
`setUpClass` drops the build in `tearDownClass` (`tools/test_suite_memory.py` fails without that); one `discover` peaks
at 2.2 GB and takes ~3 min per boot. Test classes on the default build share one build per process (`Probe.shared()`,
fresh maps, handlers and logs per caller); only a patched threshold or the wormtest scenario (`Probe.worm()`) builds
its own. Run the full suite for one boot file at a time (through `tools/heavy.py`), never two at once; for a change,
run its test modules.

## Documentation rule (mandatory)

Docs describe the current state. Keep match narratives and completed implementation steps out of active references.

- README owns orientation and workflow; CHEATSHEET owns command lookup; TESTBED owns testing and logging.
  AI-POLICY owns behavior; REVERSING owns code facts. Link to the owner instead of copying its catalog.
- `progress.md` owns the next check and unresolved evidence. Mark missing coverage as inconclusive.
  Use a targeted scenario or defer the question with a reason. Close it when the evidence resolves it.
- Mark unverified behavior explicitly. Update findings in the same session. Keep ruled-out approaches terse so
  later work does not repeat them.
- Done items are deleted, not annotated. A plan doc whose design is built is deleted in the same change; one line in
  the README "Where built designs live" list says where the code is. Git holds the history; no archive files.
