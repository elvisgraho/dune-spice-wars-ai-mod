# Fast testing: more match-minutes per real hour (research, 2026-12-16)

Goal: the AI is judged only in live matches. A 20-minute `raze` match takes about 22 real minutes, so a day gives a
handful of data points. This file ranks ways to get more AI behavior per real hour. Research only: nothing here was
built, run or installed. The game was running a match while it was written, so only read-only probes were used.

Tags: **[M]** measured from logs or the running process, **[D]** read from data or decompiled code (function name given),
**[H]** hypothesis, not yet shown.

## Headline

1. **x4 is already near what this machine can do.** The match runs at 3.1-3.9 game s per real s at nominal x4, and the
   rate falls late in the match [M]. The main thread sits at one full core [M]. A higher `speed` alone buys little. The
   lever is CPU cost per game second (render, logging), then parallel instances, then not replaying the first 10 minutes.
2. **Ranked options** (details below):

| # | Option | Speedup | Build cost | Validity risk |
|---|---|---|---|---|
| 1 | `speed 8` / `speed 16` probe (scenario macro only), measure the ceiling | 1.0-1.5x [H] | none | low |
| 2 | Skip or throttle 3D render (boot patch behind a testbed flag) | 1.3-2x [H] | small | low-medium |
| 3 | Savestate start just before the campaign (and A/B branches from one save) | -23% wall per run [M], plus lower variance | small-medium | medium (rule state is not in the save) |
| 4 | 2-3 parallel game instances | 2-3x throughput [H] | medium-high | low per match |
| 5 | Trim log volume | 0-10% [H] | tiny | none |
| 6 | Shorter scenario (earlier campaign, smaller map) | 1.2-1.5x [H] | small | medium |
| 7 | Dedicated-server (headless) mode | unknown | unknown | unknown |
| 8 | Offline replay / sim | none for AI judgement | n/a | forbidden by README for tuning |

Stacked, 1+2+3+4 could give roughly 5-10x match-minutes per hour [H]. Each factor is unproven until its first experiment.

## Evidence

### How the game turns speed into ticks [D]

`Game.update` (f@12427 in `hlboot.dat`; ids differ in `hlbootdx.dat`, resolve by name):

- `dt = min(1 / Const.MIN_GAMETICK_FPS, realFrameDt)`. If `getGameSpeed() >= 5` the clamp becomes
  `1 / Const.MIN_HIGHSPEED_GAMETICK_FPS`, and that constant is **30** (`Const` static init f@43818).
- `gdt = dt * getGameSpeed()`; `numTicks = ceil(gdt * MIN_GAMETICK_FPS)`; the loop runs `gameTick(gdt / numTicks)` that
  many times. There is **no time budget** in the loop: all ticks run, and a slow frame only lowers progress through the
  `dt` clamp. Animations use `min(speed, 3)`.
- `getGameSpeed() = state.gameSpeed * Const.Game_Speed_Levels[state.gameSpeedLevel]` (f@12385, f@12383). The UI levels in
  the data are 1, 1.2, 1.5, 2 (`Game_Speed_Levels`, `data.original.cdb` sheet 0).
- The console command `speed v` (closure f@32476 in `ui.Console`) calls `state.set_gameSpeed(v)` with **no clamp**. Our
  macros P/F10 already send `speed 4`. So `speed 8` or `speed 16` needs no code change.
- The game ships its own fast paths: `Game_FastForward_Speed` 2 (shift) and `Game_GigaFastForward_Speed` **20**
  (shift+Enter, admin only), and `AI_SimulateGameSpeed` **8** ("TESTING - how fast the game is when launching
  Simulate"). The developers ran the sim at x20 [D]. I did not find the caller of `AI_SimulateGameSpeed`.
- `MIN_GAMETICK_FPS` itself: the value was not found. It is field 4 of the `Const` static object, assigned by no
  `SetField` in the boot and absent from the cdb. Resolve it first (experiment 0 below). The tick size is
  `gdt / ceil(gdt * MIN_GAMETICK_FPS)`, at most `1 / MIN_GAMETICK_FPS`.
- **AI timing is game time.** No `logic.ai.*` function calls `sys_time` (callers of `Sys.time`, f@2191, are in the
  UI, audio, lobby, camera and `Game` only). Our rules read `state.time` (e.g. `rules/hunt/running.py`, the `Mov t =
  state.time` idiom; REVERSING "updateBlockers" throttle is `int(t/10)`). The goal feed polls every `GOAL_POLL_T` game s.
  So a faster clock does not change *when* in game time the AI acts, only how many ticks each frame runs.
- Tick size: at x1 and 60 fps a frame is one 16.7 ms tick. At x4 it is a few ticks of at most `1/MIN_GAMETICK_FPS`.
  From x4 to x16 the tick size stays the same (more ticks per frame, same size) [D]. The testbed already runs x4, so a
  move to x8 or x16 keeps the same per-tick dt as today. Going x1 to x4 is the step that changes tick size [H].

### What limits the rate [M]

Rate = game seconds per real second, from `t` (real s since process start) and `g` (game s) on `AIMOD` rows
(script `C:\ct\w\ft\rate.py`, nine archives, rate per 300 real s):

| archive id (prefix) | real min | rate per 300 s window | average |
|---|---|---|---|
| 20261216-0312 | 10 | 3.75, 3.81 | 3.79 |
| 20261216-0324 | 11 | 3.76, 3.79 | 3.76 |
| 20261216-0348 | 20 | 3.75, 3.70, 3.41, 3.14 | 3.50 |
| 20261216-0416 | 20 | 3.76, 3.84, 3.54, 3.45 | 3.65 |
| 20261216-0444 | 20 | 3.77, 3.84, 3.52, 3.47 | 3.63 |
| 20261216-0457 | 10 | 3.73, 3.77 | 3.74 |
| 20261216-0746 | 20 | 3.81, 3.90, 3.68, 3.56 | 3.73 |
| 20261216-0800 | 10 | 3.68, 3.84 | 3.77 |
| 20261216-1024 (63 game min, 107k rows) | 21 | 3.76, 2.68, 3.23, 2.65 | 3.08 |
| live match (`game.log`), per 180 s | 17+ | 3.15, 3.85, 3.87, 3.53, 2.99 | |

- Early game reaches 3.75-3.9 of the nominal 4 (94-97%). Late game and big fights fall to 2.65-3.5. The newest archive
  (1024) is the slowest overall, so cost per game second is rising with the rules and logging we add [H].
- **The sim is single-thread CPU bound.** Live process sample (10 s, then per thread 6 s): total 1.22 cores, **main thread
  0.99 core**, the next threads 0.15, 0.10, 0.06. GPU 19-37% at 255-510 MHz (idle clocks). Working set 2.4-2.6 GB [M].
- `options.ini` is already low: Windowed 1280x720, every quality 0, Framerate 60, VSync true [D]. VSync and the 60 fps
  cap do not cap game speed, because `gdt` scales with speed. So the GPU is not the limit, and the main thread is the
  limit. How the main thread splits between `gameTick` and render submission is **not measured** [H]: a Heaps/HashLink
  strategy game with many units usually spends a large share on scene sync and draw submission.
- Simple model [H]: per frame, progress is `min(frame real dt, 1/30) * speed` at x5 or more. If the sim costs `c` CPU-s
  per game-s and render costs `R` per frame, throughput approaches `1/c` as speed grows. Today's late 2.65-3.0 at x4
  means `c` is already about 0.33-0.38 CPU-s per game-s (render included). Raising speed past 4 cannot beat that. It only
  helps early game, where 3.85 of 4 shows a little headroom.

### Where a 20-minute raze match spends its time [M]

Archive 20261216-102437 (63 game min in 21 real min; first `bcamp` row at g 11.7 / real 3.7 min):

- Campaign `state` row 11.7, `muster` 13.1, `strike` 14, `direct` (base raze) waves at game **16.7-20.2, 27.6-32.3, 46.1-47.7**.
- So about 5 real min pass before the first base assault. The assault rows cover roughly 10 of 63 game minutes (15%).
  The rest is marching, waiting for cooldowns and the economy.
- Top log rows in that match: `uleave` 14.8k, `fpw` 14.2k, `micro` 10.5k, `fightb` 9.9k of 107k rows (33 MB).

## Options

### 1. Probe the speed ceiling: `speed 8` and `speed 16` (no build)

- Expected speedup: up to 2x in the first 30 game min, about 1.0x late [H]. Average 1.0-1.5x.
- Cost: edit the `P`, `F10` and `L` macros of one scenario copy (`speed 4` -> `speed 8`), `mod testbed on --scenario X`.
  Macros live in `testbed/scenario.json` / `scenarios/*.json` `macros`.
- Validity: low risk for AI decisions (game-time logic, same tick size as x4 [D]). Real-time knobs shift:
  `lateMinutes` (real min until the L boost) lands at a different game minute (x8: 1 real min = ~7.5 game min, not 3.8);
  `mod match N` real minutes cover more game time; `check-*` poll windows; goal feed latency in real s grows with speed
  (`GOAL_POLL_T` is in game s). Above x5 the dt clamp tightens from `1/MIN_GAMETICK_FPS` to 1/30, so frames slower than
  33 ms lose game time (the game falls behind its nominal speed instead of running away).
- First experiment: new scenario `fast8.json` overlaying `raze` with the three macros at 8 and `lateMinutes` halved, one
  `mod match 10`. Read rate from `t`/`g` per 300 s with `C:\ct\w\ft\rate.py`. Pass: rate above 5 for the first 300 s.
  Also compare `mod log` HEALTH and the order of `bcamp` acts against a x4 raze archive. Then try 16.
- Also, resolve `Const.MIN_GAMETICK_FPS`: dump the `Const` static object at runtime with the console, or read the `<none>`
  initializer that sets field 4 (dec of the class static init through crashlink, single function).

### 2. Skip or throttle 3D rendering (boot patch)

- Expected: 1.3-2x if render submission is 25-50% of the main thread [H]. Unmeasured.
- Seam [D]: `AppBase.render` (f@12334) renders `s3d` then `s2d` into a post-filter target, then draws the filter. Skipping
  `this.s3d.render(e)` (the world, terrain, units) leaves the UI intact. Smaller change: skip the whole `engine.render`
  call in `hxd.App.mainLoop` (f@36). `hxd.App.mainLoop` already runs `update` first, so game logic is unaffected. The
  project's boot patcher (`tools/boot.py`) already patches single calls by function name (`admin-always-on`, `ai-log`).
- Cheaper preliminary (no patch): measure whether rendering matters at all, by running one match with the window
  minimized, or with `Resolution` 640x360, and compare the rate. The harness notes computer-use minimized the fullscreen
  game once, but no rate was recorded then. This does not need a build.
- Validity risk: `Scene.render` also syncs scene objects (animation, `onUpdate` callbacks). If any game logic reads
  scene-object state that only updates in render, a skip could change behavior [H]. Check by A/B: same scenario and map
  seed (`lardah` has seed 5705907), compare `mod log` health and the sequence of `bcamp` acts. Exceptions in `mod log`
  HEALTH are the first sign. A skip behind a testbed-only flag keeps vanilla untouched.
- First experiment: `mod match 8` on `raze` with the window minimized (needs only `match.ps1` to minimize after F10 and
  skip `Focus` afterwards); read the rate. If the rate rises, build the s3d skip next.

### 3. Savestate start and A/B branches

- Facts [D/M]: console `save` (`Save.quickSave`) then `reload` (`Game.restart`, loads `PREFS.lastSave`) reloads a match in
  about 9 s (TESTBED "Pause and save/load"). The load starts paused, logs nothing until Space, and writes a new `gsess`
  token. `save/` already holds `solo_0_Atreides#quick.sav` (471 KB) and an autosave (`options.ini` `AutoSave = 2`).
- Saves the first 5 real minutes of a raze match (23% of 22), and lets two builds or switch sets run from **the same
  position**, which removes map and opening variance from comparisons. That second use is the larger gain for judging
  base-kill changes.
- Validity risk [H]: our rule state (the global maps such as `hcrush`, `bcamp` memory, goal files) lives in boot
  globals, not in the game `State`, so it is not in the save. Take the save before the campaign starts (game ~10 min, the
  first `bcamp state` row is at 11.7), when those maps are mostly empty, and check the first `bcamp` rows after the load
  match a continuous match. The loaded game also gets a new `gsess`, so `razecheck` and `mod log` need to treat it as a
  session start. Fog and RNG state in the save are unverified.
- First experiment: in the `raze` scenario, `save` at game 10 min (console, by hand or a macro), then `reload` twice and
  compare the first campaign rows with each other and with the 1024 archive. No build.
- Cost to automate: `match.ps1` needs a "load this save" path (menu to Continue or a `reload` macro, plus Space to
  unpause). Small.

### 4. Parallel game instances

- Resource cost per instance [M]: about 2.5 GB RAM, 1.2 cores (one saturated), GPU 19-37% of a 4070 Ti SUPER. So 3
  instances cost about 7.5 GB RAM, about 4 of 8 cores (16 threads), and perhaps 60-100% GPU [H]. That fits 32 GB and
  leaves room for one 1 GB `heavy.py` test run, but it breaks "one RAM-heavy process at a time" unless the rule is read
  as "one boot-loading tool at a time". The user decides.
- Blockers [D/H]: (a) Steam may refuse a second launch of the same app, but `Steam_appid.txt` is present, so a direct
  `D4X.exe` run may work. (b) Shared files: `game.log`, `prefs.sav`, `options.ini`, `save/` and both boot files live in
  the game folder. Two instances in one folder would write the same `game.log` (our log source) and `prefs.sav`. Each
  needs its own copy of the folder. The 5.4 GB `res.compressed.pak` can be a hard link or a junction, the rest is small.
  (c) `match.ps1` injects keys with `keybd_event` into the foreground window, so macros must be staggered, one window at
  a time (about 100 s each). Better: make macros fire without keys (e.g. an in-game script on load; `f@22205` is an
  existing scripted-start routine that calls `set_gameSpeed(4.0)`, camera and waits, which could be a model).
- Validity: per-match behavior is unchanged. Rate per instance may drop with memory and cache contention [H]; read the
  `t`/`g` rate on each instance and discard slow ones.
- First experiment: with the game closed, copy the folder minus `res.compressed.pak` (junction it), launch two copies
  with `testbed on` in each, stagger keys 2 min apart, and compare both rates with the single-instance 3.1-3.9.

### 5. Trim log volume

- 107k rows / 33 MB in 21 min, 14.8k of which are `uleave` and 14.2k `fpw` [M]. Logging runs on the main thread (string
  formatting plus a write) [H]. `testbed/ailog.json` already filters some rows (`micro` mode=changes).
- First experiment: one `mod match 8` on `raze` with `uleave`/`fpw`/`micro`/`fightb` off in `ailog.json` and compare the
  early-window rate with a normal match (3.75). If the gain is under 5%, drop it. Keep the rows that `razecheck` needs.

### 6. Shorter scenario

- The first assault is at game ~16.7 (about 5 real min). `mapCells` is 130 (vanilla 200, TESTBED); a smaller map
  shortens marches and the entity count, at the cost of geometry that matters to base fights (distance to the base).
  Earlier muster: more start armies and an earlier `L` boost (`lateMinutes` 1 now); the gate is a power ratio M/D
  (BASE-KILL-BRAINSTORM), so bigger armies at the start should pull `muster` earlier [H].
- First experiment: raze with `lateMinutes` 0.5 and `mapCells` 100, compare the game minute of the first `bcamp direct`.
- Prefs flags exist that may cut cost, if the scenario does not need them: `noEnvCycle`, `noWorm`, `noCloakShader`
  (`prefs.sav`, read-only look). Do not use `noWorm` for worm tests.

### 7. Dedicated-server mode (headless)

- The boot contains `--dedicated --host 127.0.0.1:6666 --conf multiconfig.sav`, `Game.isGameServer`, `updateGameServer`
  (f@12428: `gameTick(dt * speed)` once per frame, no render, no UI) and `startGameServer` [D]. That is the lobby's local
  server for multiplayer. It runs the same sim without drawing.
- Unknown [H]: whether it starts without a lobby and Steam, whether AI-only starts work, whether our boot patches
  apply (the string says `hl.exe d4x.hl`, which this install does not have; the shipped launcher is `D4X.exe`), and
  whether a server with no clients ticks at all. One tick per frame with no sub-division also means a different tick size
  at high speed. High payoff (no render, no GPU), high uncertainty. Not recommended before options 1-3 give data.
- First experiment (read-only): find where `Const.flags.gameServer` is set (`Main` arg parsing) and what `multiconfig.sav`
  holds. Do not start it while a match runs.

### 8. Measure without playing

- `mod log`, `razecheck`, `aireport`, `logdata` already read the 247 archives (about 120 matches): good for rates (done here),
  how often each attack window occurs, and hypotheses. They cannot judge a new behavior.
- README "What offline tests may check": offline tests guard against breakage and never judge AI choices or tuning
  numbers; judge play in live matches. A data-driven sim of the base fight would break that rule for tuning. Use it only to
  decide which experiment to run next, never as a verdict.

## Existing shortcuts and what is left

Already in `raze`: `startResources` (25000 Solari, 1500 Authority, Intel 1500, Agents 12), `armies` (8-12 units per
faction), `L` boost at 1 real min with forced wars, `grantDevelopments` (Siege Incentives), `switches`, `campaignTarget`
(Lardah pin), `mapCells` 130, fixed seed in `lardah`/`altar`. Remaining waste: the first 5 real min before the first
assault, the idle gaps between waves (waves at game 17-20, 28-32, 46-48), and a fresh map each time.
More shortcuts that cut early minutes, in order of cost: (a) a save taken at game ~10 (option 3); (b) a macro that grants
a mid-game state at start (`grantDevelopments`, extra armies, `resAll`), already partly used; (c) a macro that starts the
campaign sooner by raising M at the muster, validated against the M/D gate.

## Recommended order

0. Resolve `MIN_GAMETICK_FPS` (read-only, 30 min).
1. `speed 8` run (option 1) and a minimized-window run (option 2 preliminary). Two matches, no build. They say whether
   the ceiling is the sim or the render, which decides everything after.
2. Savestate probe (option 3), for fixed-start A/B.
3. Render skip patch if option 2 shows a gain; log trim if option 5 shows more than 5%.
4. Parallel instances (option 4), only after the above, since it multiplies whatever per-instance rate you have.

Scripts used (scratch, not part of the tool): `C:\ct\w\ft\rate.py`, `batch.py`, `kinds.py`, `cscan*.py`.

## First live run (2026-12-16)

Scenario `fast` (raze + `speed` 8 + `noRender3d`), archive `20261216-131648`, `mod match 13`. [M] 74 game min in
13.5 real min: 5.51 game s per real s on average (6.61 over the first 5 game-min window, 5.22 later), against 3.42
for the x4 raze `20261216-122625` (3.6-3.84 early, 3.13-3.15 late): 1.6x. Health OK, 0 traps. Every key went as
`(post)` with no WARN and no fallback, with the game window in the background. The render skip booted on both
boots (2 calls skipped). Play kept its shape: the kit strike timed out 300 s after each ring at both speeds, the base
lost 2-3%, armies inside 80 of the base averaged 1.5-1.7 with a peak of 5. One match per arm and both levers stacked,
so the share of speed and of the render skip is unmeasured [H: the late rate of 5.2 says the sim, not render, now
limits].

## Built 2026-12-16

Status per lever. Nothing below has been run: the game was closed, no build, no test.

### Built: scenario `speed` (option 1)
- Key `speed` (1-20, default 4) in a scenario. `mod.expand_macros` rewrites each macro command that is exactly `speed 4` (P, F10 and
  the L macro's last line) to `speed <v>`; F9 `speed 2` stays. Without the key the macros are identical. A bad value stops
  `testbed on` (`check_fast_keys`). One place sets the speed, so the F10 re-press in `match.ps1` (every 60 s, idempotent) now
  re-applies the scenario's speed too.
- Real-time knobs: `lateMinutes` is defined as real minutes at x4. With another `speed`, `mod match` passes `-LateGame`
  (`lateMinutes * 60 * 3.75` game s, 3.75 = measured early rate at x4) and `match.ps1` presses L when the live log reaches
  that game time (cap: `lateMinutes * 4 / speed * 2` real min). `mod match N` is still N real minutes: it prints the expected
  game minutes (`N * speed * 0.94`), so give half the minutes at speed 8. The F10 cadence (60 s real) and the 90 s late-boost
  retry are real-time and unchanged: at x8 they cover twice the game time, which is harmless (idempotent). `check-*` poll
  windows are real time too: their 10 minutes become about twice the game time at x8.
- Live proof: `mod testbed on --scenario fast8` (a copy of `raze` with `"speed": 8`), `mod match 8`, then `rate.py` on the
  archive. Pass: more than 5 game s per real s for the first 300 s; the first `bcamp state` row at about the same game minute as
  an x4 archive (11.7); the L boost row (`bthreat` hegemony 25000+) near game 225 s; `mod log` HEALTH OK. If the rate stays near
  3.8, the sim is the ceiling and speed alone buys nothing (then lean on `noRender3d`).

### Built: `noRender3d` boot patch (option 2)
- Key `noRender3d: true` adds boot patch `no-render3d` (`tools/boot.py` `_no_render3d`, listed by `mod.testbed_patch_ids`;
  never in `install`). Decompiled `AppBase.render` (f@12334 hlboot, f@12333 hlbootdx, found by name): it calls
  `this.s3d.render(e)` twice (debugging branch and try branch), then `this.s2d.render(e)`. Both `s3d` calls (ops 36 and 42 on
  both boots) become `Null` on the scene register: same op count, no jump moves. The patch raises unless it finds exactly those two
  calls on `this.s3d`, and the build re-parses and checks none remain. The UI render, the postFilter step and `hxd.App.mainLoop`'s
  update are untouched. In-memory check on both backup boots: 2 calls found, 0 after.
- Not safe to assume: `Scene.render` (f@1534) also runs `syncRec` (per-frame `sync` of every scene object), `camera.update` and the
  render context start/done. They are skipped too. `Scene.syncOnly(et)` (f@1531) does the sync without drawing, but needs a Float
  argument where the call has the engine, and an op insert shifts the jumps: left out as fragile. If game logic reads state that only
  `sync` updates, a match with the key differs from one without. Check one match for each: same `lardah` seed, compare `mod log` HEALTH
  (exceptions first), and the order of `bcamp` acts. The JIT's tolerance of the changed function is unverified until the first boot.
- Also unverified: the postFilter target is never cleared, so the window may show stale or garbage world pixels under the UI.
- Live proof: `mod match 8` on a `noRender3d` copy of `raze` at speed 4: game s per real s above the 3.75 early rate (the GPU
  clocks in Task Manager should drop too), no `ERROR`/exception rows.

### Savestate start (option 3): design only, not built
Needs more than a modest change, so no code. What a build needs:
1. A scenario key `saveAt` (game minutes, before the first `bcamp state` row at 11.7, so 8-10) and a macro `S` that runs `save`; the
   key slots are full (`MACRO_KEYS`: O P K L F9 F10), so either reuse K or extend `MACRO_KEYS` and the `shortcutCommands` array length
   (a prefs.sav format change: check `hxser` writes it back). Triggered by `match.ps1` the same way as L (`-SaveGame`).
2. A second path, `mod match --from-save`: skip O and the 28 s load, start with the menu's Continue or a `reload` macro (console `reload` is
   `Game.restart` with `PREFS.lastSave`; it needs a running game, so O is still needed once), then Space to unpause (TESTBED "Pause and
   save/load"). Press order O, `reload`, P, Tab, F10 gains nothing over a fresh start (the load is 9 s vs 28 s): the gain is the 5 skipped real
   minutes, so the save must be taken in game and kept in `save/`.
3. Our rule state (`hcrush`, `bcamp` memory, goal files) lives in boot globals and is not in the save. With the save before the campaign it
   is nearly empty, but `razecheck` and `mod log` must treat the new `gsess` token as a session start (the README log contract).
The risk is the second use (A/B from one position), which is where it pays; build it after the speed and render levers show their rates.

### Input without hijacking the keyboard and mouse (user, 2026-12-16)
- Facts [D, hlboot decompiled by name]: the game reads keys only through its own event queue. `hxd.Key.isPressed/isDown` read the
  `keyPressed` array that `hxd.Key.onEvent` fills from `EKeyDown`/`EKeyUp`; `hxd.Window.onEvent` turns window events into those, and
  an `EFocusLost` clears all keys. No `GetAsyncKeyState`, DirectInput or raw input in Haxe. The macros are polled in `Game.adminKeys`
  (O in `ui.menu.Menu.adminKeys` at the main menu) every frame as `hxd.Key.isPressed(79/80/75/76/120/121)`, each running
  `ui.console.runCommand(line)` for the prefs `shortcutCommands` slot, then `console.hide()`. Tab (9) is a separate branch of
  `Game.adminKeys` (`set_me` to the next player, camera refocus) and not a macro.
- Which boot: both `hlboot.dat` (SDL window) and `hlbootdx.dat` (DirectX window) exist; `D4X.exe` is a launcher. `shadercache.dx` suggests the DirectX
  boot, but this is not proved here. Check live (below). The Haxe side is identical, so what matters is the native layer (`directx.hdll` /
  `sdl.hdll`, not decompilable here): both take `WM_KEYDOWN`/`WM_SYSKEYDOWN` from the window procedure, which a `PostMessage` to the window
  handle reaches without focus. SDL needs a real scan code in lParam (the script sends one) and may drop key events while it holds no
  keyboard focus [H]: that is the case the fallback and `--fg` cover.
- Built: `match.ps1 -InputMode post` (default). `K.Post` sends `WM_KEYDOWN`/`WM_KEYUP` (F10: `WM_SYSKEYDOWN`/`WM_SYSKEYUP`, which is what a
  keyboard sends) to `MainWindowHandle`, lParam = repeat 1 | scan << 16 (+ bits 30/31 on release). No `SetForegroundWindow`, no Alt tap,
  no `keybd_event`; a minimized window is restored with `SW_SHOWNOACTIVATE`. The script never calls `mouse_event`/`SetCursorPos`: no mouse
  input at all (checked by reading it). `-ProcId` selects the instance and `-GameDir` its `game.log`, so two games do not share a
  window or a log. Delivery cannot be confirmed by the sender: 40 s after the first F10 the script checks that `game.log` is being
  written; if not it warns and replays P/Tab/F10 with the old path. `mod match --fg` forces the old path. A missed `O` is not retried
  (pressing O in a running match would start a new game).
- Live proof (lead): `mod testbed on --scenario raze`, then `mod match 6` while typing in another window. Expect the log line
  `pressed O (post)`, ..., `pressed F10 (post)` with no `WARN`, the game window never taking focus from the editor, `mod log` showing
  game time advancing, and for a `speed 8` scenario the `speed` macro taking effect (game s per real s above x4). Also open Task
  Manager > Details > `D4X.exe` > modules: `directx.hdll` loaded means the DirectX boot is the one in use. If the window ignores the
  posted keys (WARN, then the fallback runs), the unfocused window drops input: report it and keep `--fg`.
- Unknown [H]: whether the engine keeps running while the window is behind another or minimized (the earlier computer-use run only
  shows that minimized + `keybd_event` lost the keys, not that the sim stopped). The first live run answers it with the rate.

### Not built: an in-game autopilot (idea (a))
What exists to build on: the macros are plain console lines, run by `ui.console.runCommand` from `Game.adminKeys` each frame, so a patch can run them
without a key. The smallest hook is the start of `Game.adminKeys` (not the AI tick chain): when `state.time` passes a scenario-set time and a
per-session flag is unset, loop `shortcutCommands[slot]` through `runCommand`. Reasons it is not built here: (1) the hook needs bytecode
written and checked blind (no build, no test allowed in this task); (2) running `resAll`, `relationship` or `ai true` inside our AI tick chain,
the other hook, mutates state mid-tick (diplomacy during an army loop) and was not judged safe; (3) Tab (`set_me`) and `O` (menu) are not
macros: `O` needs `Menu.adminKeys` or a launch argument (`Const.flags.quickStart` exists, set in `Main` argument parsing: not read yet; Steam launch
options are the user's, and starting `D4X.exe` directly broke the testbed boots before, progress-log 2026-10). With posted keys the hijack is gone
anyway, and the keys only fire at start, on L and on the 60 s speed re-press. Why F10 is re-pressed: match 33 (2026-10-25) stayed at x1 after the L
macro, which then had no `speed 4` line; every shipped L macro now ends with `speed 4`, so the re-press is a safety net for any other reset. To find
what else resets the speed, decompile `State.set_gameSpeed` callers (not done).

### Log trim (option 5): proposal only, nothing removed
Rows in the 63-game-minute archive 20261216-1024 (107k rows): `uleave` 14.8k, `fpw` 14.2k, `micro` 10.5k, `fightb` 9.9k = 49.4k rows, 46%. Who reads them
(grep of tools/): `uleave` only `inject.py` (emitter) and `test_order_trace.py`: the best candidate to gate. `fpw` and `fightb` are read by `aireport.py`
only (reporting, not a verdict). `micro` is read by `microtrace`, `logdata`, `logfeedback`, `razecheck` tests: keep. Proposal: a scenario key
`quietRows: ["uleave", "fpw", "fightb"]` that `inject.py` skips emitting, default empty, and a first measurement run (option 5's experiment) before building:
the gain is unproven (0-10% [H]) and the rows feed `mod log --around` timelines. I did not touch `inject.py`.
