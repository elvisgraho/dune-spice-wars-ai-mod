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
- [AI-IMPROVEMENT-PLAN.md](docs/AI-IMPROVEMENT-PLAN.md) covers measured caching, deferred debt-disband cost and experiment guardrails.
- [LOG-CONTRACT.md](docs/LOG-CONTRACT.md): the declared log rows.
- [STRATEGY-FEEDBACK.md](docs/STRATEGY-FEEDBACK.md): remaining unbuilt review joins, sparse instrumentation, and post-pilot win model.
- [COMBAT-FEEDBACK.md](docs/COMBAT-FEEDBACK.md): remaining unbuilt survivor wake-up (outcome review, engine events, opening observer, and combat fixes are built).
- [AUTONOMOUS-DIPLOMACY.md](docs/AUTONOMOUS-DIPLOMACY.md): remaining unbuilt local trade terms/valuation and live checks.
- [COMBAT-PUSH.md](docs/COMBAT-PUSH.md): remaining unbuilt item 4 (concentration beyond base-kill, gated on items 1–3 live checks).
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

### What offline tests may check

Offline checks guard correctness. Judge gameplay in live matches against a comparable baseline.
For a documentation-only change, review the referenced code, links and diff. Editing parsed doctrine or
gear tables counts as a behavior change.

- Check engine and data contracts, including valid emitted instructions, wrapper call counts on each
  path, cleanup of claims and dead entities, and readable log rows. Keep a plain execution smoke for a
  new section with no other coverage. Exercise error and cleanup paths when those contracts change.
  An emitted `MakeEnum` must give exactly the construct's parameter count (bcheck rule `enum`, an error, never
  baselined): a wrong count crashes D4X.exe at load, which no AI-behavior test would show.
- **Argument types (bcheck rule `argtype`).** HashLink moves a call argument into the callee's slot as it is; it
  converts nothing. A pointer argument must already have the parameter's layout: the same type, an obj of a
  subclass for a parent-class parameter, any vdynamic (obj, enum, fun, array, virtual, dynobj, Null<T>, Dyn) for a
  Dyn parameter (bytes, hl.Type, abstract and Ref need `ToDyn` first), a Virtual of the same field list for a
  Virtual parameter (an obj, dynobj or Dyn-typed register needs `ToVirtual`). A Dyn register into a class, enum, fun
  or Null<T> parameter is not judged (no op shows what it holds). `B.call` converts to a Virtual parameter itself;
  a hand-written `fb.op('CallN', ...)` does not. Covers Call0-4, CallN, CallMethod / CallThis (callee found by proto
  index up the super chain) and CallClosure on a fun-typed register. Accepted like `unassigned` in the baseline.
- Check tooling against malformed input, repeated events, missing data and session boundaries.
  Keep fixtures independent of preferred targets, transient phase choices, tuned thresholds and exact prose.
- For a decision with several valid answers, supply the choice as test input and check its consequences.
  For example, a rejected attack must contribute no committed power. Which army tries next, or whether
  to try again, belongs in live evaluation. Keep explicit player constraints and engine rules enforceable.
- Ask of every new assertion: if a smarter AI chose differently here, would this fail? If yes, it steers; do not write
  it. Assert invariants instead: the run reaches any legitimate exit (list every exit in the stop set), values stay
  in range or in the offered set, a result is monotone in an input, claims and records are released, one call per
  command, a row is readable. Do not pin the exit label, return branch, count of actions, chosen target, reserve,
  threshold or formula output of a decision. A comment that says "no assertion on a number" does not make an
  assertion on its consequence neutral. When a live match exposes a bad choice, the test for the fix covers the
  contract it broke (a trap, a stale claim, an unreadable row), never the replacement choice.
- Investigate a failure first. Fix a regression if the contract still applies. If a check encoded an
  obsolete preference, replace that assertion with the invariant it was meant to protect and explain the
  change. Retain independent coverage. A passing smoke test establishes execution only.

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
| `rules/heal/`, `hunt/`, `annex/`, `opsbrain/`, `bkcamp/` | Rule packages split by responsibility |
| `tools/goalspec.py`, `goalfeed.py`, `rules/goals.py`, `goalcheck.ps1` | Goal file contract, its writer, the read-only game hook and its pause / save-load live check |
| `tools/aireport.py`, `logfeedback.py`, `logdata.py`, `logarchive.py`, `matchoutcome.py` (outcome category per session, launch record), `scorecard.py`, `razecheck.py` | Reports, validation, export and archives |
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
