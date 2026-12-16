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
