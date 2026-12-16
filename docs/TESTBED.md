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

`ai-mod\mod.cmd match [minutes]` (default 17; `tools/match.ps1`): launches through Steam (or uses the running game), waits 30 s for the menu, then O → 45 s load → P → Tab → F10 (x4), runs the given real minutes, closes the game normally (`CloseMainWindow`, killed after 30 s; prefs.sav is rewritten on exit). At x4, 17 min real ≈ 60-70 min game time. Exit 2 = the game vanished mid-run (crash). Run it in the background and read `mod log` afterwards.
- Keys (default since 2026-12-16): `WM_KEYDOWN`/`WM_KEYUP` posted to the game window's own handle (`PostMessage`, F10 as the SYS pair), no foreground change, no `keybd_event`, no mouse. `mod match N --fg` (`match.ps1 -InputMode fg`) is the old path below. If `game.log` is not being written 40 s after P/Tab/F10, the script says so and presses P/Tab/F10 again the old way. `-ProcId`/`-GameDir` pick an instance and its folder.
- Old path: `keybd_event` with scan codes after an Alt tap + `SetForegroundWindow` on the game window, per key. Computer-use tools don't work for this: each screenshot / key call left the desktop in front and minimized the fullscreen game, so keys landed nowhere. No screen capture is needed; `mod log` (HEALTH, game time, AI OFF windows) is the check.

`ai-mod\mod.cmd testbed off` restores vanilla (boot files from `backup/`, pack removed, prefs macros restored).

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

Seed stays random (`PREFS.seed = 0`). AI difficulty is **Insane** (hard-coded in `allFactionsNewGame`). Hegemony, political and economy victories are blocked, so matches run until military supremacy.

## Scenario knobs (`testbed/scenario.json`)

`factions` (2–7, from Atreides/Harkonnen/Smugglers/Fremen/Corrino/Ecaz/Vernius; DLC factions need the DLC), `humanSlot` (index in data order of the faction you start as), `mapCells`, `noFog`, `startResources`, `armies` (unit ids must belong to that faction; see `unit` sheet), `constants` (`{"AI_X": 5}` or a per-difficulty list), `macros` (key → console lines; `{WAR_ALL}` expands to War between all `factions`, `{humanSlot}` to the index).

Fast-testing keys (docs/strategy/FAST-TESTING.md; absent = unchanged behavior, a bad value stops `testbed on`):
- `speed` (number 1-20, default 4): every macro command that is exactly `speed 4` (P, F10, L) becomes `speed <v>`; `speed 2` (F9) stays. `lateMinutes` stays "real minutes at x4": `mod match` converts it to the same game minute (`lateMinutes * 60 * 3.75` game s, read from the live log, real time `lateMinutes * 4 / speed` x2 as the cap). `mod match N` stays N real minutes, so at speed 8 give half for the same game time; it prints the expected game minutes. Above x5 the engine's frame clamp tightens (1/30 s), so a slow frame loses game time: measure game s per real s from `t`/`g` rather than trusting the nominal speed.
- `noRender3d` (bool, default false): adds the `no-render3d` boot patch (testbed only; `AppBase.render` skips both `s3d.render` calls, the UI and the game update stay). It also skips the scene objects' per-frame sync, so compare one match with a normal one before trusting it. The window shows the UI over an undrawn world.

`mod testbed on --scenario <name>` overlays `testbed/scenarios/<name>.json` on the base scenario.
Top-level keys replace; later builds and `match` keep the selected variant until the next `testbed on`.
`factionResources` overrides shared starting resources for named factions.

| Variant | Use |
|---|---|
| `altar` | Altar capture-ownership reproduction, based on `raze` with map seed 5705907. Use `mod match 14`; verify claims against minor-raid defense. Combat timing can differ |
| `late` | Late-game leader containment; L boost after `lateMinutes` real minutes, normally 6 |
| `lardah` | Lardah capture and worm recovery on map seed 5705907, with `campaignTarget` pinning Harkonnen's foothold capture to Lardah. Use `mod check-lardah` |
| `raze` | Short campaign test; boost after 1 real minute, larger armies and forced wars against the boosted leader. Use `mod match 20` to cover multiple attack windows; not an economy/expansion test |
| `wormtest` | Lardah's setup plus `wormTest`: sandworms spawned beside AI armies on purpose. Use `mod check-worm` (see below) |

Starting Hegemony resources are ignored by the game, so L grants the boost through `resAll` and `res`.
`res` targets the faction currently in view (`game.me`), which follows Tab; do not assume a fixed leader.
Check `bthreat` to confirm the recipient. `charter DuneGovernor <faction>` can set up a Governor test.

After the boost, the macro and match script restore x4. If the L press misses, the script checks `bthreat` after
90 seconds and retries, at most three presses, until a faction reaches 25k Hegemony.
Both boot files are patched; which renderer the launcher selects remains unverified.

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
- `startResources` above a resource's storage cap never arrives: the game clamps the start stock to
  `resource.stats[0].baseStock` (Authority 500, Influence 200, Manpower 300, Plascrete 5000; lardah `snap` g 0 showed
  Authority 500 for 1500). A scenario key `"resourceCaps": {"Authority": 1500}` raises that cap (data patch, all
  factions, whole match). Only `lardah.json` sets it. The other scenarios' Authority / Influence / Manpower /
  Plascrete starts are still clamped.
- `"switches": {"BC_ROTATE": true}` turns rules/thresholds.py switches on (or off) for this scenario's build only: `testbed
  on` puts them in AIMOD_SWITCHES, which thresholds.py applies at import, before any rule copies the values. An unknown
  name or a non-bool stops `testbed on`; a different set re-patches; the boot record archived with each log names them.
  `raze.json` turns every base-kill experiment on. The defaults stay off for plain installs.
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
Without this, whichever kind first had an army on sand won, and Regroup got 2 of 14 episodes (match 2026-12-15 16:30).
The `wormtest` scenario allows 36 episodes: its first 14 were spent by log time 241 of 658. The army must pass the
engine's `canBeWormTarget`, must not be marked by a worm yet, and must have no worm within `WORM_NEAR`. The rule
spawns a non-instant worm (`State.spawnDebugWorm`) 45 away on worm-strikable sand and logs `wtest`
{f, a, oid, ot, ph, x, y, k}.

`mod check-worm` runs `testbed on --scenario wormtest`, a 10-minute match and the strict log checks. It then prints
the episodes; `mod log FILE --worm-episodes` prints them for an existing log. Each row shows the army's first
`wflee`/`wlet` within 25 s (and `weaten`), its order's fate within 60 s (kept, phase change, or end with its reason),
the phases of `worm.build_worm_release` moves, `wrel`, and how many orders linked to the army ended Cancel. Linked
orders are the spawn's order plus the orders on the army's worm moves. Exit 0 needs 3 warned episodes for each kind;
otherwise the exit code is 3.

It proves the flee and release logic on demand for each order kind. It does not prove behavior around natural worms:
the spawned worm starts at a chosen distance. It also does not tell the worm-test spawn apart from another worm that
arrives during the episode.

## Reading what the AI did

After a match (game can stay open), run `ai-mod\mod.cmd log`. The default report puts health and evidence-linked findings first, followed by faction outcomes, campaign base HP/damage per observed attack window, command sources and log-volume contributors. Parser failures and partial recovery are visible. No detected patterns does not mean the AI played well.

Use `--json` for the same analysis with all findings and coverage metadata. Use `--details` for the full report described below, or `--score` for the existing scorecard. `--all` also selects the detailed report with non-military orders. `--around MM:SS --event KIND` narrows a timeline; repeat `--event` to combine kinds. Raw faction filtering matches `f` exactly.

Health includes uncaught game exceptions and caught rule failures. Historical AIMOD-only logs report game health as unavailable. A new full archive has a `.meta.json` sidecar; source locations for step probes come only from its frozen map, never a later build's `work/crumbs.json`.

`micro` uses `mode=changes` by default: previous state is read for that army, identical states/targets/points are omitted, and the original game call always runs. `testbed/ailog.json` `micro_repeats=true` restores all observations after `testbed on`. Real command attempts (`dact`) remain complete. Entity `id` and order `oid` are match-local identities. Economy snapshots omit the truncated gauge-map text; gauge attempt/outcome traces remain.

**Order trace (Military sieges: `sa` set, i.e. Annex, Liberate, Pillage, PillageSietch, Raze, Dismantle).** Rows of other orders are unchanged.
`arm` (str) lists the order's armies as `id/dist/b` joined by `|` (at most 24): `id` = the army's entity id (the `a`/`ent` id of `micro`
and `dact`), `dist` = integer `Entity.getDistTo` to the order's target (`-1` without a target entity), `b` = `b` when the army is in the
target structure's `siege.besiegers`, `-` when not (always `-` for a target that is not a structure). `?` = no list.
- `order` (addOrder): the existing fields plus `arm` = the armies handed to the order, with their distance, at assignment.
- `phase` (changePhase / nextPhase; `ph` = the phase before), `stop` (src = the caller) and `end` (`why`): the same `arm` = the armies still in the order at that moment.
  A jam in Regroup reads as the `stop` row (`why` Cancel, src `AIOrders.checkRegroupOrder` or the cancelling closure) with every army's distance and whether one besieges.
- `uleave` (new): one row per call of `AIOrder.removeUnit` / `removeUnits` on a siege order, written before the engine removes them, so the order still lists the army.
  Fields: `via` (`removeUnit` or `removeUnits`), `oid`, `f`, `ph`, `n` (armies in the order before), `tgt` (ent), `arm` (the leaving army / armies in the `arm` format).
  `removeUnit` is logged only for an army that is in the order, `removeUnits` only for a non-empty list (vanilla calls it empty on most order ticks: 14,749 empty calls in a 20-min raze match, archive `20261216-102437`). Callers: vanilla's dead-army sweep (checkOrderTerminations' closure, `removeUnits`), an army taken by
  another order (`addOrder`, `removeUnitFromOrders`), the rules' fallthrough to vanilla, and the rules' own `_order_change` removals (these also write `dstop`).
  Vanilla cancels the order in the same call before Action (phase < 5) or when it empties, so a `stop` row follows with the cancel reason. The rules `okeep` / `tkeep`
  paths take armies out without calling the engine and write no `uleave` (they have their own rows, no `oid`).
- No periodic row: the order's armies' distances are logged at every phase change, stop and end; a timer row needs per-order state and a hook point that only the rules own.
Read a siege with `grep "oid : N"` over `order`, `phase`, `uleave`, `stop`, `end`. Test: `tools/test_order_trace.py`.

`--details` reports military order timelines, targets, force sizing, phase changes, outcomes, marks, rejected picks,
operations, awareness and rule diagnostics. `--all` includes non-military orders. `--around MM:SS --window 30`
shows nearby decisions; repeat `--event` to select kinds. For awareness rows, `S/V/M/L/H` mean sand, visible, moving,
losing supply and hostile zone. `raid:<kind>` identifies neutral raiders; `*` means the raid targets this faction.

Add traced functions in `testbed/ailog.json` and rebuild. Full logs and matching maps are archived in `work/logs/`
because the game overwrites `game.log` on launch. Report an incident with its time, faction and observed problem.

`bcamp` rows of the direct raze: `field` (the sticky field target, every 30 s) and `fdrop` (why it was let go) carry `ratio` (x100 in the log: the base owner's visible power near the base over ours; 30 = the BC_FIELD_K bar) so a log shows why a field army was taken. `latch` (tgt the base, d, army, ot) is logged once per go when a wave army first stands within BC_LATCH_R 250 (the approach ring) of the base and its order does not target a village (`ot` is its order target kind: none / other / base): from that row on the wave's objective is the base and no turret village is chosen in that go. A `field` row after it is only the sticky target's bookkeeping; the commands name the base.

Kit strike rows (switch `BC_KIT_STRIKE`, default off; `rules/bkcamp`): `bcamp` act `kitwait` (the muster holds the go:
no member holds Defense Breaches; every 30 s, `el` s into the muster, `M`, `D`, `sab` Defense Sabotage held),
`kittimeout` (BC_KS_KIT_WAIT 600 s passed, the go starts without the kit), `kring` (the assembly ring point `x` / `y`
100 from the base, `tv` turret villages counted, `key%` the bearing's score), `kstrike` (`why` bar / timeout, the
commit into the base) and `kitend` (the trade ended the go: `lost` wave armies gone, `peak`, `hp%`).
Gather rows with the switch on (every 30 s per member while the ring gate waits): `ring` (the coalition's present power), `D`, `Da` (D - Dg, floored at 0.4 x D), `Dg` (this member's gun-cover reading), `M`, `Mn`, `n` (this member's armies counted at / near the ring, within 310 of the base) and `n80` (of them inside the guns, 80). The bar is ring >= 1.0 x D, or 0.7 x M, or BC_KS_DA_K 0.6 x Da. `kring` also carries `pen` (10 per member whose staging direction is more than 90 degrees from the ring's bearing: 0 = every member's march clears the guns; the ring used to be picked only away from the turret villages, 180 degrees from Fremen's staging, and its armies walked past the base). `bcamp` act `in80` (before the commit, once per army per 20 s): `a` the army standing inside 80 of the base, `d` its distance.

`bcamp` `state` (every 60 s per faction) and `phase` rows carry `M` (mustered power, staging side included) and `Mn` (the part of M within BC_M_R 450 of the base), always, switch on or off. Comparing them shows how much of M stands at the base; with `BC_M_NEAR` on, the go ends on `Mn` after BC_M_GRACE s.

Base-kill instrumentation (logging only, always on; `rules/bkcamp/member.py`, `numbers.py`; docs/strategy/BASE-KILL-BRAINSTORM.md step 1 and Plan B's shadow log):
- `bcamp` `act: bcp` (one per campaign pass of a faction in phase 2 = the go, at most one per 4 s): `tgt` (the base), `life` / `lifemax` (the base's raw hp, whole numbers; `hp` stays the rounded percent of the state row), `n80` (this member's armies within 80 of the base, harvesters excluded), `D` (the shared D), `Dg` (the base's gun cover, this member's reading of the forecast's cover term), `Da` = max(D - Dg, 0) (the defender's army part). Coalition armies inside 80 = the sum of `n80` over members' rows at that time.
- `bcamp` `state` rows (every 60 s) also carry `Da` and `Larm` (the leader's armies within 450 of its base).
- `window` rows (Plan B shadow): per faction, `Da` under half its running median for 60 s. `w: open` when the 60 s are met (`t0` = when it started, `dur` = 60), `w: close` when `Da` is back over half (`t0`, `dur` = the whole window, `g` = its end). Also `Da`, `med` (the median), `tgt`, `f`. The median is a frugal tracker (x1.03 / x0.97 a pass, frozen while `Da` is under half of it), seeded by the first `Da`. A window still open at the match end has no close row. Every member logs its own; `razecheck` merges them.
- `mudead` row (switch `MU_DEAD_STAGE`): the campaign muster walks an army to a staging structure marked dead (`hbad`) by a plain move instead of a Patrol order. Fields `f`, `s` (the staging structure), `a` (the army). At most one per structure per 30 s. No row = no army hit a dead staging structure; the Patrol-cancelled-in-Waiting strict finding should stay at 0.
- `capyield` row (switch `CAP_YIELD`): a campaign capture took an army out of its Patrol / Discovery order (`removeUnit`, also logged as `dstop`). Fields `f`, `a`, `mission` (the capture target), `ot` (order type: Patrol or Discovery), `oid`. At most one per army per 30 s. Count them against the strict finding "Military order overlaps a recent campaign capture assignment".
- `razecheck`: Defense Breaches reads raw `life` of the `bcp` rows (hp/min; the percent fallback for old logs prints `%/min`). Field hysteresis compares the take gap to 0.1 s (a 59.99 s pair is a 60 s pair) and lists `fdrop` by `why`; pairs after a `fog` drop (the designed drop after BC_FIELD_FOG_HOLD under BK_FIELD_HOLD) are counted apart from breaks.
- `tools/razecheck.py` prints `metric` lines after the grades (not graded): siege rate (base %/min while a coalition army stands inside 80, mean / peak armies inside), armies lost per 1% of base (`odead` of coalition armies within 250 of the base), strike-window seconds and base % lost per minute inside against outside windows. An archive without the new rows prints `no-data`.

Filtering `log --raw` rows by game time: match the field as `, g : ` (hunt start rows also carry `ng : `, and a split on `g : ` takes that one and silently drops the rows).

### Data contracts and exports

`--entity ID` finds references to that entity, including targets and awareness arrays; `--order ID` matches `oid`
only. Clock resets greater than one second split concatenated logs into sessions, so reused match-local IDs do not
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

Format-3 archives preserve original bytes, including line endings. The `.meta.json` sidecar binds the full content,
source map and metadata by SHA-256. Writes use atomic replacement; an orphan or damaged archive is never reused as
verified. These checks detect accidental corruption, not deliberate modification of both data and digests.
Step-probe source locations require verified content binding and a matching installed build. Legacy format-1/2
sidecars remain readable but their maps are withheld as `legacy_unbound`; unknown provenance is reported and alone
does not fail strict mode. Concatenated sessions never share one sidecar's source map.

## Goal transport (read-only)

A goal tells an AI faction which outcome to pursue, such as "capture village 1304". This slice only delivers and
acknowledges goals: the game reads them, checks them and logs the verdict, and the AI still plays vanilla (plus our
rules). Contract: docs/AI-REDESIGN.md "Live steering contract"; code: `tools/rules/goals.py`, `tools/goalfeed.py`,
`tools/goalspec.py`.

1. Build with `GOALS_READ = True` (`tools/rules/thresholds.py`), then `mod.cmd testbed on` with the game closed.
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

`work/goals.json` is `{"updates": [...]}` with the latest update of each faction; `work/goals.state.json` counts
revisions per faction. Both outlive the match, so an old update is accepted at the next match's first poll unless
its updates are pinned with `--match` (the 20:18 `wormtest` match took the 19:56 match's goals at g 0.1).
`check-worm` and `check-lardah` move a leftover `work/goals.json` to `goals.previous.json` before launch; for a
match started by hand, delete it.

Events:

- `gsess` (tok): a new State (match start or load); polling starts.
- `gack` (f, rev, status, why, kind, tgt, exp), once per faction and revision: `accepted`; `rejected` with `why` the
  first failed check (`shape`, `faction`, `revision`, `stale`, `field`, `version`, `match`, `expires`, `op`,
  `goal`, `kind`, `priority`, `target`, `changed`, and `observed` with `GOAL_STALE_CHECK`); `duplicate` (why = its first outcome) for the same revision
  with the same content. The order and rules are in the `rules/goals.py` docstring. `f` is absent for an
  unknown faction; `kind`, `tgt` and `exp` echo only valid-typed values, never the file's text.
- `gfile` (why, sz): `size` (over `GOAL_MAX_BYTES` 4096, not read), `read` (the read failed: retried next poll),
  `json` (doesn't parse), `format` (not `{"updates": [...]}`). Logged once per file version.
- `gfx` (f, st, rev, tgt, and sc0 / sc, n or need / qty), with `GOALS_USE`: in an Annex scan of a faction with an unexpired
  accepted capture goal, `boost` when the target is a candidate (its score sc0 became sc = sc0 x `GOAL_W`: 3 normal,
  10 high), else `nocand` (n candidates); `lead` (a high goal only, after the Annex value's rescore) when the target is a valid
  candidate and leads the choice (sc0 its score before, sc after: raised to 1.01 x the best other, or unchanged when already ahead); `wait` when the target is the best pick but unaffordable and `aswap`
  leaves it standing (need = the first resource it lacks, qty = how much, `?` / 0 when the game gave none). At most one row per status, faction and `GOAL_LOG_T` 30 game s.
  `holdend` (f, rev, tgt, qty, age; switch `GOAL_HOLD_CAP`, default off): the hold stood `GOAL_HOLD_MAX` 300 game s with
  the missing qty not shrinking, so it ended for good (`aswap` resumes; the goal stays a score weight). Logged once per goal.
  `GOAL_STALE_CHECK` (default off) rejects an update whose `observedGameS` is not a number or is more than
  `GOAL_STALE_MAX` 120 game s before game time: `gack` rejected, why `observed` (`stale` already means a revision
  not above the last accepted one). Turn both on for a match with a scenario `"switches": {"GOAL_HOLD_CAP": true,
  "GOAL_STALE_CHECK": true}`.

The game reads the file when its size or whole-second mtime changed; `goalfeed` makes every write's mtime a second
later than the last. Latency is up to `GOAL_POLL_T` game seconds after the write (1.3 real s at the 3.78 game s per
real s of a `wormtest` match). Live (2026-12-15): the path resolves from the game, and each ack came 0.0-0.7 real s
after its write, measured to +-1 s (`gsess`'s token pins the log clock to whole wall seconds).

Pause and save/load (2026-12-16, `tools/goalcheck.ps1`): while paused (Space) the game makes no poll: a goal
written then got no `gack` in 20 real s at a frozen game time, and was accepted 1.4 game s after resume. The console
command `save` (`Save.quickSave`) and then `reload` (`Game.restart`: loads `PREFS.lastSave`) load the match in about
9 s. The loaded game starts paused and logs nothing until Space. Then it logs a new `gsess` with a new token, and
the file's last update, an already accepted revision, is accepted again at the first poll. To rerun, from `ai-mod`,
with the game closed and `testbed on --scenario wormtest` installed, start these two together:
`mod.cmd match 7 *> C:\ct\w\gm.txt` and `pwsh -File tools\goalcheck.ps1 -MatchOut C:\ct\w\gm.txt`. The
script sends keys with match.ps1's method (US layout scan codes, `/` opens the console) and prints each step's rows.
It reads game.log with ReadWrite sharing: the running game holds the file open for writing.

## Steered match (LLM sidecar, `tools/steer/`)

An outside process follows `game.log`, builds a digest of one faction (about 0.6-1.5 KB, hard cap 4 KB), wakes a
provider only on real events and writes `capture` goals through `goalfeed`. Design and guards:
[strategy/LLM-STEERING.md](strategy/LLM-STEERING.md) sections 2-4 and 6. No bytecode change is needed; the two switches
above add the in-game bounds.

Command: `mod.cmd steer ...` (the same as `python tools\steer ...`). It is a `mod.cmd` subcommand because the other
goal tools are (`mod.cmd goal`), the venv python is picked up, and the game paths resolve from `ai-mod` whatever
the current folder is. One steered faction per run (`--faction`); the other factions are the control.

1. Dry run over an archive (writes nothing; use it before every live match, and to compare providers on one log):
   `mod.cmd steer --faction Atreides --provider random --seed 1 --replay work\logs\X.log [--lines 5000] --digest-log C:\ct\w\d.jsonl`
   The report is JSON on stdout: events per game hour, calls, digest bytes, edits accepted, guard rejections by reason.
   A replay has no game, so an accepted edit gets a synthetic `gack` (goal shown as accepted and progressing) and
   `--sim-latency` (30 game s) stands for the provider's delay.
2. A live match with the goal switches on (scenario `"switches": {"GOAL_HOLD_CAP": true, "GOAL_STALE_CHECK": true}`),
   the game running, the log of this match being `game.log`:
   - `mod.cmd steer --faction Atreides --provider random --seed 1 --live` (the noise control),
   - `mod.cmd steer --faction Atreides --provider claude --live` (needs `ANTHROPIC_API_KEY` or `ant auth login`;
     `--model claude-sonnet-5-5` for a cheaper model; the default is `claude-opus-5-5`),
   - `--provider none --live` builds digests and counts the calls it would make, and never writes a goal.
   Start the sidecar BEFORE the first AI tick, or pass `--from-start`: it pins its updates to the match's `gsess`
   token, and without that a leftover `work/goals.json` of an earlier match is not protected (delete it first for a
   match started by hand). It stops after `--idle-exit` real s (600) without rows, `--max-real-s`, or Ctrl-C, and prints
   the report. It never launches or closes the game.
3. Outputs: the report; `work/steer/<faction>-<provider>-<time>.ledger.jsonl` (every decision: edit, trigger, why, the
   metric it expects to move and its review time, then `hit` or `miss`); `--digest-log` (digest and events of each call).

Guards the sidecar enforces (Step 1; numbers are proposals, `--dwell`, `--window`, `--stale-s`, `--budget-goal` override
four): digest freshness, a valid `expect`, a target from the digest, no edit while the goal is progressing (a P0 event
lifts that), a named trigger, dwell 180 s, no return to a dropped target for 600 s, 2 goal edits per 600 s, lock for
900 s after two misses in a row. A `clear` and a `noop` are free. A game-side `gack` rejection marks the ledger entry
`game:<why>`. Providers: `none`, `random` (same menu and guards, the noise control), `claude` (Anthropic SDK, structured
output). The SDK is imported only when `claude` is chosen. A local model is another class in `steer/providers.py`.

## Base-kill rotation row (`rot`, switch `BC_ROTATE`, default off)

`AIMOD {e : rot, f, act, a, hp, d, age, why, ph}`, written by `rules/rotate.py` from the fight retreat wrapper. `act`:
`out` (a wave army of the current go inside `ROT_R` 100 of the base, life under `ROT_LIFE` 40%, walks to the point
`ROT_OUT_R` 130 out on the ray base -> army; `hp` life and `d` distance when it left), `safe` (alive beyond `ROT_SAFE_D`
100: it survived the walk out), `back` (released at `ROT_BACK` 70% life, `why life`, or after `ROT_CAP` 90 s, `why
cap`), `in` (inside 100 again), `dead` (`ph` the phase it died in: 0 walking out, 1 out, 2 after release). `age` is
the seconds since `out`. The experiment: one raze match, count `out` rows and, per `a`, `safe` and `in` within 120 s.
60% of exits with `safe` and `in` is proven, under 40% is dead (docs/strategy/BASE-KILL-BRAINSTORM.md Plan C).

## Measuring

Copy `validation/case-template.json` per experiment: units lost, retreat success, target switches, engage/retreat oscillation, time to first contact. Keep scenario and difficulty identical between baseline and patched runs, and run several seeds; one match is noise.
