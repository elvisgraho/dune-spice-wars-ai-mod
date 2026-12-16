# Mod compatibility study (read-only; 2026-12-16)

Goal: our AI must play with whatever content another mod adds (factions, units, buildings, operations, research) and
must never freeze or break the game on content it does not know. This note records how the game loads mods, what our
install does next to them, which hard-coded assumptions exist, how failures are contained, and the smallest fixes.
Nothing here was run in game. Items marked *unverified* are read from code only.

## 1. Load model

- The game has no mod folder, manifest or Workshop loader. `find Workshop` is empty; the only UGC strings are
  `canSeeUGC` / `checkUGCPrivilege` (platform privilege checks). A mod is an extra Heaps pak next to the exe.
- `$Main.loadPak` (f@21420 in hlboot.dat, decompiled): loads `res.compressed.pak`, then `res.compressed1.pak`,
  `res.compressed2.pak`, ... until the first missing number. Later packs replace same-path files whole. There is no merge.
  A pack that carries a `version` file must equal `Const.getVersion()` or the game logs "Invalid PAK version"
  (REVERSING "Engine"). `data.cdb` is one file, so two mods that ship it conflict: the later slot wins entirely.
- `DataCache.reloadDB` (REVERSING): a `data.cdb` whose SHA-1 is not the shipped one logs "Modified data.cdb" and sets
  `everCheated`; the `constant` sheet must keep `Count` at index 1310 ("Constants mismatch"). So a data mod can edit and
  append rows but not insert constants before `Count`.
- Compiled game code (hlboot.dat / hlbootdx.dat) is not loaded from packs. Only an in-place file replacement changes it.
  A data-only mod (new faction, unit, building, research, mission rows) never touches it.

How our install sits in that model (`tools/mod.py`):

| Piece | What it does | Other mod touches it |
|---|---|---|
| Data pack (`install`, `testbed on`) | `install_pack` mod.py:314 writes the pack in the LAST free slot. `base_db` mod.py:255 builds on the data.cdb of the last other mod pack (the one the game would use), else vanilla. `apply_data_patches` mod.py:99 applies 16 row edits (10 constants, 4 unit flags, 1 resource, 1 mission; patches/data.json). | Merged at build time. A row or value the other mod removed or changed is skipped / kept theirs with a warning (mod.py:113-123). Only the strict vanilla base errors. |
| Data of another game version | `base_db` mod.py:269 refuses a data.cdb whose `Count` index differs. | Refused with a clear error. |
| Boot files (testbed only) | `patch_boots` mod.py:394. Patch only if the file is the baseline original or already ours (hash). Backup in `backup/`. | Refused (`SystemExit`, mod.py:417). Never overwritten, never merged. A bytecode merge is impossible; refusing is right. |
| Pack order drift | `pack_check` mod.py:336 warns when our pack is not last or the other mods' packs changed since the build. | Warning only, and only from `verify` (called by `testbed on`/`status`, mod.py:52-58, 513). `launch` (mod.py:867) is `os.startfile(steam://...)` with no check. |
| Build-time content | rules read `work/data.effective.cdb` (`game_data.game_rows(sheet, vanilla=False)`), written by `build()` mod.py:293. `tool_hash()` mod.py:349 includes it, so a changed mod set re-patches the boots. | Content lists (units, buildings, resources, airfield-less factions) follow the mod set at the last `testbed on`. |

Facts that matter:

1. The code (all rules) ships only through the testbed boot patch (`patches/bytecode.json`: the three boot patches are
   all `scope: testbed`). The plain `install` is 16 data edits. Boot conflicts are therefore a testbed-only concern today.
2. Our pack holds a whole `data.cdb` copy. Whatever the game's data is at build time is frozen into our last slot.
   Two ways that goes wrong (both *unverified* in game, both follow from loadPak order):
   - another pack installed or updated after ours: its `data.cdb` replaces ours silently at game start (our 16 edits and
     everything we merged are gone; the boots, built on the old effective data, keep running);
   - a Steam game update that changes `data.cdb`: our stale full copy still replaces the new one in the last slot, so
     the game would run old data (or reject it on a changed constant count). `verify` (mod.py:52) compares only the two
     boots and the exe to `baseline.json`; the data hash is compared only in `original_db()` mod.py:66, which runs at
     build.
3. Steam update of the boots: Steam restores the vanilla boots; `restore_boots` mod.py:432 leaves a non-ours file
   untouched. Safe.

## 2. Hard-coded assumptions in `tools/rules/*`

Counts below come from an AST scan (string constants outside docstrings equal to a row id of the vanilla data.cdb) and
from grep. Method: scratch scripts in `C:\ct\w`, results read by hand.

### 2.1 Faction kinds as strings (Atreides ... Vernius)

`Faction.kind` is a String, not an enum index. There are 64 code string constants naming a faction id, all compared with
`String.__compare` or looked up in a build-time dict. 22 are in `thresholds.py` tables, 27 in `opsbrain/`
(loadouts, agents, casting), rest scattered.

| Where | File:line | Unknown kind at runtime |
|---|---|---|
| Fremen special cases | dmz.py:262, 421; fopen.py:47; raid.py:622; siege.py:322; strat.py:844; annex/valuation.py:127 | No match, generic path. Silent. |
| Smugglers special cases | orni.py:73; uhq.py:165; annex/valuation.py:454 | Same. |
| `SPICE_ANY=('Fremen','Vernius')` | thresholds.py:660 (uses: build.py:445, annex/scoring.py:565, valuation.py:67, 911) | A new faction counts as a spice-needing faction. Reasonable default. |
| `FP_SKIP=('Fremen',)` | thresholds.py:416, peace.py:279 | New faction can be force-peaced. |
| `ANNEX_SPECIALS` per-faction bonuses | thresholds.py:678-690 | Base bonus only (dict `{faction: bonus}` has no entry). |
| Agent categories | opsbrain/agents.py:9-17 | Loop falls out, vanilla scores kept. |
| Op loadouts | opsbrain/loadouts.py:9-20, `WANTS_DEFAULT` :27 | Default loadout (Supply Drop, Scavenger Team, Decoy Thumper, Gear Sabotage). |
| Doctrine tables | doctrine.py:410, 456 | No table: vanilla; unit outside table: vanilla score x `MOD_K`. |
| Airfield-less factions | thresholds.py:659 `AF_NONE = no_building_factions('Airfield')` | Computed from the data in effect. Already mod-aware. |

Result: an unknown faction kind never traps. It runs the generic version of every rule. AI-POLICY.md:294 already states
this and marks it *unverified* in game.

### 2.2 Row ids as strings (units, buildings, missions, abilities, regions)

Vanilla-id string constants in rules by sheet: mission 114 (opsbrain), ability 31, building 40, region 34, structure 10,
unit 8, resource 20, constant 3, siegeAction 65, militaryGauge 27, baseAction 20.

- Missions: `OPS_MISSIONS` = vanilla mission ids (loadouts.py:31). A mission not in it stays vanilla's: bought, launched,
  kept (ops.py:43, 90; buying.py:106). A vanilla mission another mod deletes: our want never matches. Harmless.
  `MDefenseSabotage` (ops.py:136 area `build_ops_keep`): compared, no match = no-op.
- Buildings: econ.py:56-64 (`PC_BUILD`, `FACTION_BUILD`, `NUKE`), build.py:81/452/500. All string compares against a
  runtime id. Unknown building: not matched, vanilla score. `value_table()` econ.py:240 builds the economy value of
  EVERY building from the effective data, so modded buildings are valued.
- Units: `Ornithopter` orni.py:96 / `Faction.getUnitMax(fac, 'Ornithopter')` on a missing id: *unverified* (0 or a
  throw; orni.py:105/117 `build_orni_refund/crew` have no trap of their own, see 3). `Shuttle` orders.py:393, ride.py:448 are ability ids compared by string.
- Regions: `ANNEX_SPECIALS` thresholds.py:678-690 is a build-time dict keyed by region id; an unlisted special keeps
  the default `ANNEX_SPECIAL`.

### 2.3 Build-time raises on data (the one place unknown content can stop an install)

These run in Python while building, not in game. A raise aborts `testbed on` before any file is written (fails closed,
the game stays vanilla).

- `doctrine.py:73` `ValueError('doctrine: unknown unit ...')`: `_uid_of` maps the display names in
  `docs/strategy/DOCTRINE.md` to unit ids using `game_rows('unit', False)` (the effective data). It tries the exact
  (faction, name), then a substring match that must hit exactly one unit. A mod that renames a unit, or adds a unit of
  the same faction whose name contains `Rifleman`-style short names twice, raises here.
- `doctrine.py:103` `column sums to 0`, `doctrine.py:171` `unknown gear` (same class, gear display names).
- 100 other raises (`expected 1 X call in Y`) check bytecode shape; they fire only on a game update, not on mods.

### 2.4 Enum indexes (188 `EnumIndex` ops, 59 files)

They compare against indexes of enums compiled into hlboot (order types, results, baseAction, siegeAction, DisplayTarget,
...), many resolved with `names.index('Invalid')` at build. A data mod cannot add a value to a compiled enum. The risk is
a game update, which `verify` / the per-site `expected N` raises already catch. Not a mod risk.

### 2.5 Numeric ids baked at build time

- Attribute indexes: `OPER_ATB=1534`, `DIST_COST_ATB=952`, `DD_ATB=969` (thresholds.py:133, 505, 698),
  `DD_DRAIN_ATB=455` (travel.py:75). Read through `getAtbVal` / `hasAttribute`, so they work for any faction that has the
  attribute (mod-friendly). They are literals, not resolved by name; the file rule "resolve constants by name"
  (game_data.const_index docstring) is broken here. A mod that inserts attribute rows before them, or a game update,
  shifts them silently. *Unverified* whether the game's `attribute` index is also compiled (then only a game update
  matters).
- Constants: `const_index` game_data.py:21 resolves by id against vanilla rows. Count is pinned by the game, so safe.
- Resource row index: econ.py:244-261 maps `ri` (position in the effective `resource` sheet) to an id and bakes `ri` into
  `getCachedResNetProd(fac, ri)`. A mod that inserts a resource row before the end shifts it; appended rows are fine.
  The mod set is read at build time only.

### 2.6 Array / count assumptions

`aiDifficulty` indexes `fValuesCache[const_index][difficulty]` (common.py:17-24, four difficulties). Faction loops use
`ArrayObj.length`. No fixed faction count found; `WAR3` (loadouts.py:25) is a name tuple. *Unverified*: nothing audited
line by line.

## 3. Failure containment

What is contained:

- Every rule is built with `fb.try_()` / `end_try` (inject.py:219-237). A trap swallows the exception and execution
  continues after the guarded block. 139 of the 168 emitted builder functions (AST scan of `FB(` users) contain a
  `try_()`. `TRAP_LOG` logs `trap` (src, err) at most every 30 s per rule (common.py:892-949).
- The per-faction tick: `aware.install` aware.py:300 redirects the `updateBlockers` call in `AIMilitary.regularUpdate` to
  a wrapper that calls vanilla first (outside any trap), then `aimod_aware` and the rule tick, each in its own trap
  (aware.py:317-323). `build_chain` common.py:809 calls ~40 members; each member has its own throttle and trap.
- Vanilla call wrappers (inject.py `wrapper`, `trace_wrapper`) call the original outside any trap and run our part
  inside one (inject.py:511, 561). Gating wrappers (doctrine dpick, ops-block, heal picks) call vanilla first and only
  adjust its result, so a trap leaves vanilla's answer.
- `bcheck` lints trap leaks, register kinds, unassigned reads and frame size (128 KB budget; the game quit at 209 KB).

Entry points with no trap of their own (28 builders; AST scan, then read):

- Query helpers only called from guarded rules: world.py `build_pw/threat/neutral/terrain/own/free/land/home/supok/raidsup/
  militia/short/cover/silence/sieged` (world.py:8-1136), memory.py:41 `build_danger`, strat.py:40 `build_fpow`,
  strike.py:84 `strike_skip`, sweep.py:16 stub. A throw propagates to the caller's trap. *Unverified* per call site.
- Direct redirects into vanilla call sites with no trap: deploy.py:43 `build_ability_gate`, deploy.py:69 `build_air`,
  ops.py:114 `build_ops_keep`, orders.py:563 `build_dead_resupply`, orni.py:105/117 `build_orni_refund/crew`,
  uhq.py:69/94 `build_uhq_value/best_gain`, common.py:809 `build_chain` itself. The ones read (ability_gate, ops_keep) call
  vanilla first and null-check; they are small and carry no content ids except `MDefenseSabotage`. The rest were not
  read.

What traps cannot contain:

- Infinite loops: 329 `loop_head` sites, no iteration cap or time budget anywhere (grep for budget / watchdog found only
  `RIDE_MAX`, common.py:262). Loops walk game arrays by length, so growth in content costs time, not a hang.
- Raw `GetArray` / `SetArray` past the end (no bounds check in the op), stack or memory exhaustion, frame size.
- State written before a throw: claims, throttle stamps, hunt maps. A rule that traps every tick leaves half-updated
  maps (sweep.py cleans dead keys only).
- The failure is silent from the player's view. Only `trap` rows and `rfail` rows (crumb probes) show it.

Fail open per faction, sketch:

1. Build-time set `KNOWN_KINDS` = ids of the vanilla `faction` sheet rows the rules were tuned for (the seven houses).
   Resolve it by name, as `no_building_factions` does.
2. One emitted predicate `aimod_known(fac) -> bool` (String compare of `fac.kind` against the set; false on null).
3. Gate the chain: `build_chain` (common.py:809) returns at once for an unknown faction when the switch is on
   (`MOD_FACTION_VANILLA`, default False; new switch per the batch rules). The same predicate can guard `aware`
   (aware.py:317). That covers every rule that runs in the tick (~40) with one edit.
4. The vanilla-call wrappers (about 25) stay as they are: they already return vanilla's answer on a trap and treat an
   unknown kind as generic. Gate only those a decision proves harmful.
5. Log one `modfac` row per unknown faction per match so a live match shows which factions ran vanilla.

## 4. Data-patch conflicts

- Only value edits by id and path; no row added, removed or reordered (CLAUDE.md rule held; checked in
  patches/data.json: 16 edits, sheets constant/unit/resource/mission).
- Merge rule mod.py:99-127: apply if the current value equals `expected`; if it already equals ours, count it; else keep
  theirs with a warning (non-vanilla base) or abort (vanilla base). Path errors skip with a warning on a mod base.
- Conflicts are whole-value: `resource CommandPoint prodGoals` and `mission MSupplyDrop aiWeights` replace whole arrays,
  so any change by another mod inside them keeps theirs for the whole array.
- New rows by another mod are carried (our build starts from their file). Nothing of ours indexes by row position in a
  data sheet except the build-time resource index (2.5).
- Not handled: a mod that ships ITS data.cdb after we install (the game takes it, ours is lost, see 1.2); a game update
  of the data (see 1.2); two other mods each with a data.cdb (the game already ignores the earlier; `base_db` follows the
  later, consistent).
- Testbed scenarios (`apply_scenario`, mod.py:142) edit more data; testbed only.

## 5. Proposed changes, ranked by risk (smallest first)

Risk = chance of a broken install or broken game with another mod, not effort.

1. **DONE (ee4e415).** **Do not abort an install on unknown content (doctrine.py:73, 103, 171).** On a non-vanilla data base, skip the
   unit / gear / column with a printed warning instead of `raise`. Keep the raise on vanilla data so a game update still
   fails loud. Evidence: the only data-dependent raises in `tools/rules`. Build-time only, no runtime change; the switch-off
   build is byte-identical on vanilla data.
2. **DONE 2026-12-16 (`pack_check` + `launch_check`, mod.py).** **Check at launch, not only at install.** `launch` and `match` call `verify()`/`pack_check()` first and
   refuse (or print a loud warning) when our pack is not last, the other packs changed, or `res.compressed.pak`'s
   `data.cdb` no longer hashes to `baseline.json` `database_sha256` (game update; our full copy would override the new
   data). Evidence: mod.py:336-346, 52-58, `original_db` 66-75 not reached at launch.
3. **DONE 2026-12-16 (pack info now records `base_data_sha256`; `pack_check` compares build and hash).** **Record game build in the pack and compare** (`info['game_build']` already written, mod.py:294-295): `verify` also
   compares the pak's data.cdb hash. Same fix as 2, listed apart because it can be done in `verify` alone.
4. **DONE (ee4e415).** **Resolve the four attribute indexes by name at build** (thresholds.py:133, 505, 698; travel.py:75) from the
   `attribute` sheet of the vanilla data, as `const_index` does for constants. Today a literal.
5. **LINT DONE 2026-12-16 (bcheck `untrapped` issue kind, baseline-acceptable with --reason; findings not yet triaged).** **Audit the untrapped redirect builders** (section 3 list): add a `try_()` or prove null-safety, and let `bcheck`
   report any function reachable from a vanilla call site without a trap. A lint is the durable form.
6. **Per-faction vanilla fallback gate** (3, sketch): one switch, default off, one predicate, one edit in `build_chain`.
   Only worth building once the user chooses policy A below.
7. **Stale-build guard at runtime** *unverified idea*: bake a hash of the effective data into the boot and log it, so a
   log row (`aimod_data`, once per match) shows which content set the boot was built on versus the pack that loaded. The
   game cannot read pack files from our code without new engine calls; the hash only has value if it is compared with
   something the game exposes (for example row counts of `unit`/`faction` in loaded `Data`).

Not worth doing: merging boot files (impossible, refusal is correct); touching the 188 `EnumIndex` sites (game-update
risk only, already guarded by `verify`).

## 6. Decisions only the user can make

- **Unknown faction policy. DECIDED 2026-12-16 (user): "Our generic AI".** A modded faction keeps our generic AI, not vanilla; item 6 (vanilla fallback gate) is not wanted. The `modded` scenario (TESTBED.md) runs this live: a Corrino clone with a new kind. Sites that switch on the kind string with no default branch decide whether it is really generic: opsbrain/agents.py:47 (unknown kind keeps vanilla agent scores, not our order). Before this decision the options were: keep the generic version of our AI for a modded faction (today), or hand it to vanilla.
  Generic plays with the new content (our econ, doctrine and ops fall back to defaults) but runs tuning made for seven
  houses. Vanilla is the safest and the weakest. The gate in 3 supports both.
- **Generic profile (done 2026-12-16, `rules/opsbrain/kinds.py`).** The one place that says what a kind outside
  `KNOWN_KINDS` gets. Agent steer: `GENERIC_AGENT_CATS` (Space Guild, Choam, Field, Counter-Intel: the categories the shared ops need) replaces
  vanilla's scores, which the fall-through used to keep. Operation purchases: `GENERIC_WANTS` (already the default branch of
  `loadouts._wants_for`; now named there). Casting: `is_kind` passes for an unknown kind, so each kind-specific trigger
  (Extraction Network, Cease Fire, Combat Drugs, Hiding Tracks, Awaken the People) also runs for it, still gated by the op
  being held. A null kind skips all. Known kinds behave as before (the emitted code gains a bool and compares). Kind
  branches that are a plain "is it Fremen / Smugglers" test (dmz, fopen, siege, raid, strat, orni, uhq, annex/valuation)
  already treat an unknown kind as the other case; the annex special tables carry a default beside the per-kind map.
  Duplicates of the kind list: `thresholds._FACTION_KINDS` (validates `VANILLA_FACTIONS` only, so a modded kind cannot be
  named there on purpose). Check in a live `modded` match: no `opcast` / `ophold` row for it naming a Smugglers, Atreides,
  Harkonnen or Fremen op unless it holds one, an agent-steer effect (its agents fill Space Guild first), no crash rows.
- **Data delivery.** Keep shipping a whole `data.cdb` pack (last slot; any later pack or game update can supersede it,
  re-run `install` after every mod change), or move our 16 value edits into the boot patch (no `data.cdb` replacement,
  so no conflict with other data mods and no stale copy after a game update; but then the plain data-only release
  disappears and every user needs the boot patch, which conflicts with any other boot patcher). Either way the user
  should say whether a release without boot patches is a goal.
- **Auto-remove on mismatch.** DONE as warn plus refuse: `launch` / `match` warn on every pack problem and refuse only when the base `data.cdb` no longer hashes to baseline.json. Open: whether to auto-uninstall. When `launch` finds our pack stale (game update, order drift), warn only, refuse, or
  uninstall it automatically.
- **Scope of "other mods".** Which mods matter first (data-only content packs are covered by this note; a mod that
  patches hlboot cannot coexist and is refused by design).
- **Live check.** Nothing about modded content has been run. A scenario with a one-row data mod (new faction clone of
  Corrino, a new unit, a new mission) in a testbed match is the evidence for 2.1 / 2.2; the lead must run it.
