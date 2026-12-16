# Mixed play: a human, vanilla AIs and several steered AIs in one match

Feasibility study, read only (2026-12-16). Written from the source and the docs, with no game launch, no `mod.cmd`
build and no test run (a match was running). Everything marked [R] is read from source or docs; [U] is unverified and
names the check. A decompile of single functions would settle most [U] items and was skipped to keep the RAM free.

Goals asked for:

1. Our AI works while a human controls a faction.
2. Our AI and the vanilla AI run in the same match, so the benchmark is one match.
3. The steering channel (tools/steer, goals.json, goalfeed) serves several independent agents, one per faction.

| Item | Verdict | One line |
|---|---|---|
| 1. Human in a slot | Feasible today, one live check missing | Our per-faction tick only runs inside a live AI controller. Human proposals and war/truce targets are the only places we act on a human. |
| 2. Mod vs vanilla per faction | Feasible, medium work; "pure" vanilla is partly impossible | Code can branch per faction. The data pack (`patches/data.json`) is global, so vanilla factions still see it. |
| 3. N steering agents | Feasible, small work | The file format and the sidecar are already per faction. One unlocked read-modify-write in `goalfeed.publish` must get a lock. |
| 4. Benchmark | Feasible after 2 | Needs a fix for the human-slot difficulty bias and a coalition confound, both below. |

## 1. Human play

### How a human slot works today [R]

- Scenario `humanSlot` picks the faction you start as (docs/TESTBED.md:44). Macro `O` runs `allFactionsNewGame
  {humanSlot}` (testbed/scenario.json macros): every other faction gets an AI at Insane, the human slot gets none.
- Macro `P` runs `ai true` (testbed/scenario.json macros; TESTBED.md:12): it makes the human slot an AI too. `mod match`
  presses P and Tab on its own (TESTBED.md:19). For a human session press O and never P, and do not use `mod match`.
- Tab takes control of a faction and switches its AI off (`Player.onConnect` -> `set_isAI(false)` -> `suspend()`,
  REVERSING.md:59). Our `isai-guard` lets that call through to vanilla: it only short-circuits `set_isAI(true)` on a
  faction that is already an inited AI (tools/rules/isai.py:25-32).

### Why our rules do not run for the human [R]

- The whole per-faction tick chain (strat, hunt, raid, ops, bkill, bkcamp, dmz, goals, ... tools/behave.py:339) is entered
  from one place: the `updateBlockers(dt)` call inside `AIMilitary.regularUpdate`, redirected in tools/aware.py:300-323
  (docstring aware.py:15: "runs only for live AI"; REVERSING.md:169). A human faction has no running AI controller, so
  `regularUpdate` never runs for it. No rule in tools/rules tests `isAI` itself except the goal reader.
- Vanilla-function wrappers (about 60 call-site redirects in 32 files, count by grep) only run when vanilla AI code
  calls them, so they too are reached only through an AI controller.
- Query code already tolerates a null controller: tools/rules/common.py:110 ("null for a human player"), `_order_of`
  (common.py:104-133), `world.py:963` and `world.py:1140` (reads "human and AI sieges alike").

### Every place that acts on, or about, a human faction

| Place | file:line | What it does to a human | Gating |
|---|---|---|---|
| Strike, raid, annex, siege, hunt, base-kill campaign | rules/strat.py, raid.py, siege.py, bkcamp/ | Our AI attacks the human's armies and villages as it would any enemy | Normal war rules and fog; legitimate |
| Base-kill leader and war declaration | rules/bkill.py:332-339 | May declare war on a leader, which can be the human | Public threat table; at war only with a faction in the plan |
| Coalition truce offers | rules/bkill.py:342-369 | Sends the human a Normal Non-aggression Pact offer. A human is not asked to be "in the plan" (`get_isAIPlayer` false jumps to `tr_go`, line 369: "a human decides itself") | Retry throttle `TRUCE_RETRY`; the human can refuse |
| Campaign counting | rules/bkcamp/numbers.py:110-124 | A human at truce with us and at war with the leader counts toward M only within `BC_MUSTER_R` of the target, never in P | Designed for humans (user 2026-10-24) |
| Peace gate | rules/peace.py:23-150 | Refuses the human's treaty offer (`TradeManager.refuseTrade`) while one of our Military orders is in Engage/Action on that human's structure | Only at war, only with a treaty in the deal, not while we are besieged. This vetoes a human proposal; vanilla would accept by trade value (peace.py:3) |
| Treaty scope | rules/peace.py:153-217 | Rewrites `OnNewTreaty` events for our controller only (fixes a vanilla bug); the human is a party, not a target | Runs per AI controller |
| Force peace | rules/peace.py:227- | Offers the human a forced treaty only when Atreides' attribute allows it and we are besieged | Own faction only |
| `isai-guard` | rules/isai.py:16-53 | None for a human: `v` false or a non-AI faction goes to vanilla | Explicit conditions |
| Goal hook | rules/goals.py:273-274 | A goal for a human faction is rejected (`isAI` and `aiController` required) | Explicit |
| Data pack | patches/data.json | Constants are `AI_*`, unit flags are the AI-buy bit, `MSupplyDrop` weights and `CommandPoint.prodGoals` are AI goals. None reaches a human [R, from the `why` text of each entry; the unit `flags` bit 0 meaning is as stated in the entry] | Data sheet semantics |
| Scenario cheats | testbed/scenario.json | `startResources` and `armies` apply to every faction including the human; `{WAR_ALL}` forces war with the human; `noFog`/`K` are global | Testbed only; drop them for a fair human game |

Nothing in this table steers, claims or issues orders to the human's armies, operations or orders. The task claims
(`tkp`/`tkt`) and the worm/rally/ride maps are keyed by our own armies [R: tools/rules/tasks.py; REVERSING.md:227].
A human is just another enemy in the shared world model; the AI sees only what fog shows it (README: "our AI
respects fog").

### Unverified, with the check

- [U] That a Tabbed-off or never-AI faction receives no tick row. Check: start with O, press neither P nor Tab, play
  60 s, then `mod log` and look for any row with `f` = the human's faction (`strat`, `snap`, `order`). The last
  archived log with the human slot starts as AI at g 0 (P is pressed at once), so no archive answers this.
- [U] `get_isAIPlayer` (bkill.py:369, numbers.py:114). The comment treats it as "AI-controlled player"; a decompile of
  `ent.Faction.get_isAIPlayer` confirms it is false for a human and true for an AI with or without our rules.
- [U] Whether a suspended controller (Tab) still delivers `AIOrders.onEvent` and keeps a stale `aiController`. Our
  wrappers read `controller.owner` only; no known harm, but it is the one path where an off faction runs our code.

Smallest first step: play one match by hand, O only, and read the rows. No code change.

Decisions only the user can make: whether `humanSlot` should keep the testbed cheats (resources, armies, `{WAR_ALL}`)
for human sessions, and whether the peace-gate veto of a human's treaty offer is wanted. It is our existing policy but a
human can find a silent refusal odd.

## 2. Mod and vanilla factions in one match

### Verdict

No engine limit applies. Each `Faction` owns its own `AIController` (REVERSING.md:5, :133), the lobby config has a
per-player `ai:{difficulty}` (REVERSING.md:68), and the bytecode is one program that can branch on the faction at
runtime. Two different bytecodes are impossible and not needed. What is hard is that our patches replace vanilla
behavior in place, so "vanilla" needs an early-out in each of them, and the data pack cannot be switched per faction.

### Where our patches enter

| Layer | Entry | Count | Early-out by faction | Effort |
|---|---|---|---|---|
| A. Tick chain | `AIMilitary.regularUpdate` -> `updateBlockers` redirect, tools/aware.py:300-323; chain built at behave.py:339 | 1 hook, ~45 rules | One check on `mil.controller.owner` before the `aware`/`hunt` calls | Easy (about 15 lines) |
| B. Event wrappers | `tradeRequestReceived` (peace.py:23, call site :145), `AIOrders.onEvent` (peace.py:153, proto entry :212) | 2 | Faction is `arg0.owner` / `arg0.controller.owner`, already read | Easy |
| C. Veto of vanilla operations | `Spying.tryLaunchOperation` (ops.py:26-75, `fac = arg0.f`), tryArmyAction op-list strip (ops.py:76-), `sdrop-block` (sdrop.py) | 3-4 | Each reads the faction already for its log row | Easy to medium |
| D. Call-site wrappers around vanilla AI calls (scoring, build, army, doctrine, heal, micro, orders, join, raid, rally, ride, siege, worm, spos, strand, deploy, memory, ...) | per-site redirects, no shared factory | ~60 in 32 files (`grep` count) | A prologue per wrapper: "if faction is vanilla, call the original". Each wrapper already falls through to vanilla on a trap or a null | Medium, mechanical, the bulk of the work |
| E. Crash and null fixes | `fix_busy_siege`, `fix_shuttle_null` (behave.py:121-122), siege/order fixes in rules/orders.py | ~10 | Do NOT gate: vanilla crashes without them (bytecode.json `aware-ai`: "getUnits busy filter crashes") | Keep on |
| F. Logging | `ai-log` hooks on `logic.ai.*` (inject.py EVENTS, :932-947) | ~14 | Keep on: a vanilla faction's `snap`, `order`, `end`, `fight` rows are the benchmark data | Keep on |
| G. Data pack | patches/data.json | 16 entries | Impossible per faction (global sheet) | See below |

Why D is not free: every wrapper builds its own register file and its own trap labels (`end`, `g_end`, `gv_no`, ...), so no
single emitter can inject the check. Proposal: one helper `vanilla_gate(fb, b, fac_reg, label)` in rules/common.py that
emits "load faction, look up the vanilla set, jump to `label`", and add the call to each wrapper's trap. With the
vanilla set empty the helper emits nothing, so the default build stays byte-identical (README "switch off" rule; verify
with `tools/bhash.py`).

How the set is known: a scenario key `vanillaFactions: ["Fremen", ...]`, read at `testbed on` the way `factions` and
`switches` are (TESTBED.md:44, :50) and baked into the build as a faction-kind test. Swapping which faction is vanilla
costs one `testbed on` (about 30 s of build), not a code change. A runtime file (like `work/goals.json`, which the game
already polls, rules/goals.py:121-143) would avoid the rebuild but adds a second reader; not worth it first.

### What cannot be made vanilla: the data pack

`patches/data.json` edits global sheets, so a vanilla AI sees all of it [R]:

- Constants `AI_WarzonePowerEstimation_RetreatRatio` (a range, not per difficulty), `AI_BuildingScore_*`,
  `AI_Sandstorms_Siege_ZoneDistance`, `AI_Ornithopters_ReconRatio_*`; `AI_PowerBalance_VillageDefense_*` at difficulty
  slots 1 and 3 (Medium, Insane).
- `resource CommandPoint.prodGoals` (the AI's goal schedule).
- `mission MSupplyDrop.aiWeights` (weight 5 for every AI type). With the veto gated off, a vanilla AI would launch
  Supply Drop.
- `unit` flags on `A_Drone`, `C_Drone`, `V_Special`, `F_Ship` (the "AI may recruit" bit): a vanilla AI will buy these and
  our `doctrine` rules will not limit it.

Options, cheapest first:

1. Define the baseline as "vanilla code on our data pack". Honest, zero work, and arguably the fairer test of the
   rules and tick chain alone. State it in every result.
2. Gate the effects that matter in code: wrap `pickBuyableUnit`/unit-flag read for vanilla factions, keep the
   MSupplyDrop veto on for them. Medium work.
3. Move the constant edits into the code path (read the constant through a wrapper that returns the original for
   vanilla factions). Needs `Const` lookup wrapping (REVERSING.md:39: `Const` f@2200/2195); large, touches every
   `valueCache` read, and the cache is per difficulty not per faction. Not recommended.

Do not reuse the per-difficulty trick (give vanilla factions a lower difficulty slot): it changes vanilla's strength, so
the comparison is no longer against vanilla Insane.

### Risks beyond the data

- Shared global maps. They are keyed by faction, army, order or village (`mem`, `tkp`, `akeep`, `bkv`, `bcsg`, `goalfx`,
  `aord`, ...). A gated vanilla faction writes none of them. Any wrapper that is not gated writes entries for vanilla
  factions; the sweep (rules/sweep.py) removes only dead entities. Gate D completely or the maps fill with foreign keys.
- Coalition logic. `bkv` (base-kill level per faction) exists only for mod factions. A vanilla AI has no `bkv`: in
  bkill.py:369-374 it is skipped (not offered a truce unless level >= 1), and in numbers.py:104-114 it is not counted as a
  partner (`isAIPlayer` true -> skipped). So the code already behaves as "another AI that is not in the plan". Our truce offers
  to a vanilla AI never go out; it accepts or refuses an incoming one by its own rules (peace gate gated off: trade
  value). [R, from source; U in play]
- The mod factions cooperate (coalition truces, shared leader, MUSTER). Two mod factions against two vanilla ones is a team
  game, not a clean per-AI comparison. See section 4.
- Vanilla ops path vetoed. Layer C blocks every non-vanilla-listed operation for everyone (ops.py:1-11). Gated off, vanilla
  runs its own operations; check that our `opveto`/`opvan` rows stay silent for them.
- Difficulty. Slot 0 is the human slot; after `ai true` it reads Medium values (patches/data.json `why` of
  `AI_PowerBalance_VillageDefense_*` slot 1). Every existing match has one Medium faction. For a benchmark it must be set
  to Insane (see 4).
- The checks: bcheck runs two builds; add one with the vanilla set non-empty, plus a smoke that every wrapper still reaches
  its original once (README "What offline tests may check"). Never test which choice a rule makes.

### Smallest first step

Layer A plus B plus C only, behind a switch `VANILLA_FACTIONS` (empty = unchanged build). That already removes our hunt,
raid, strat, base-kill and operations from the vanilla factions. It is not yet a vanilla benchmark (D and the data pack
remain), but it can run immediately as a "no tick chain" arm and shows whether the gating mechanics work. Then D, one file
at a time, each with the `bhash` identity check.

Decisions only the user can make: which baseline definition (option 1 vs 2), and whether crash and null fixes (E) may
stay on for vanilla factions (they must, or vanilla crashes; they are not "our behavior").

## 3. Steering several factions

### What is already per faction [R]

- `goals.json` is `{"updates": [...]}` with one entry per faction and a per-faction `revision` counter in
  `work/goals.state.json` (tools/goalfeed.py:16-19, :55-73; tools/goalspec.py: `faction` in `UPDATE`). The game side keys
  its effects and records by faction (`goalfx`, `goalrec`, rules/goals.py:331, :572-600) and reads the one shared file
  once per changed size/mtime (goals.py:121-143).
- `Sidecar(faction, provider, ...)` owns its digest builder, event detector, guards and ledger (steer/sidecar.py:56-70).
  `DigestBuilder.observe` drops every row whose `f` is another faction (steer/digest.py:55-56) except the public
  `bthreat` win-ETA row (digest.py:52-54). Ledger files are per faction and time (`work/steer/<faction>-<provider>-<time>.ledger.jsonl`,
  TESTBED.md:307).
- The log follower is read-only and holds no lock on `game.log` (sidecar.py:207-225), so N followers are fine.

### What breaks with N agents

Progress (2026-12-16): point 1 is fixed. `goalfeed.publish` takes `work/goals.lock` (msvcrt) itself; the sidecar's outer lock is
gone. `tools/steer/stress_publish.py` is the N-process check (written, not yet run). Sidecar state is per faction (item 3 of the brief: see report).

1. `goalfeed.publish` does read, modify, write of `goals.json` and `goals.state.json` with no lock
   (goalfeed.py:60-77). Two sidecars writing within the same few ms lose one update (a lost-update race; each `os.replace`
   is atomic, the pair is not). Likelihood is low (2 edits per 600 s per faction by design), consequence is a silently
   dropped goal. [R; a two-process test would show it]
2. The game polls by whole-second mtime and `goalfeed` bumps the mtime to at least one second past the previous file
   (goalfeed.py:50-51), so all agents together are limited to one write per second. Fine at this edit rate.
3. `mod.cmd steer` takes a single `--faction` (TESTBED.md:290). N processes work today except for point 1.
4. A single `goalfeed` revision per faction is shared by process, which is correct, but the `--match` pin (`gsess` token)
   must reach every process; the sidecars each read it from the same log.
5. Isolation. The digest filters by `f`, so an agent gets only its own faction's economy, orders and candidate targets
   (own `ascore` rows, which come from our fog-respecting rules) plus public `bthreat`. It never sees another faction's
   rows because the agent does not read the log, only the digest [R]. Leak risks: (a) an agent that is also given shell or
   file tools can read `game.log` and every faction's rows; (b) the shared `goals.json` shows every faction's goal target to
   anyone who reads it; (c) `ascore` `o` (target owner) is public knowledge of an owner the faction already sees.

### Smallest design

- Lock in `goalfeed.publish`: take an exclusive lock on `work/goals.lock` (`msvcrt.locking` on Windows, or create the
  file with `O_EXCL` and spin 50 ms) around the read-modify-write. About 12 lines. This alone makes N `mod.cmd steer`
  processes safe.
- One MCP server per steering agent, started with `--faction Atreides` (stdio). The faction is fixed at launch, so an agent
  cannot name another faction: isolation by construction, no auth. Each server owns a `Sidecar` with a `PullProvider`
  instead of an LLM provider. Tools exposed:
  - `steer_state()` returns the digest (<= 4 KB) and the queued events;
  - `steer_wait(timeout_s)` blocks until `EventQueue.ready` (the current wake rule), then returns the same;
  - `steer_set_goal(target_id, priority, trigger, expect)` runs the existing `Guards.check`, then `goalfeed.publish`, and
    returns the verdict (accepted, or the guard reason);
  - `steer_clear_goal(trigger)`; `steer_ledger(n)` returns the last n ledger entries with hit/miss.
  The only change in the sidecar is to split `_call` (sidecar.py:124-157) into "build digest and events" and "apply an
  edit", so the pull provider can sit between them. The guards, ledger and goal checks stay as they are.
- Run: N servers, N agents, one game. Start every server before the first AI tick or pass `--from-start`
  (TESTBED.md:303-306). Each agent holds only its server's tools.
- Per-faction goal files would need a bytecode change (the path is a constant in rules/goals.py); not needed.

Unchanged limits: one goal kind (`capture`), two edits per 600 s per faction, dwell 180 s (TESTBED.md:310-313). The
LLM-STEERING.md section on "how many factions are steered" (:463) left this as an open decision; this design answers it
without bytecode work.

Decisions only the user can make: how many factions to steer at once (N agents cost N times the API), and whether steered
factions may differ in model or prompt (it breaks a clean comparison between agents).

## 4. Benchmark plan

### Design

One match holds all arms, but fairness needs the contrast to be per faction, not per team.

- Primary: 1 mod faction vs 3 vanilla, repeated four times with the mod faction rotated through the four factions. Each
  faction then plays both roles across the series; the only thing that differs between a mod and a vanilla run of a given
  faction is the controller. Add 4 all-vanilla matches (each faction's own base rate) and, if useful, 4 all-mod.
- Secondary: 2 mod vs 2 vanilla. Report it separately. The mod pair runs coalition truces and joint campaigns (bkill,
  bkcamp, MUSTER) while the vanilla pair does not, so a result is "mod team vs vanilla team", not "mod AI vs vanilla AI".
- The steered arm (section 3) is a third controller; run it only after the plain mod arm has a baseline.
- Same seed per row of the table: scenario map seed and starting positions are fixed per match index (`mapCells`, the
  `altar` variant shows a seed knob, TESTBED.md:56), then the controller assignment is rotated across that seed.

### Confounds to remove first

1. The human slot reads Medium difficulty after `ai true` (patches/data.json). Set the slot to Insane or exclude that
   faction from the comparison; otherwise every match has a systematically weaker faction. Needs a difficulty fix in the
   testbed, or run 5 factions and treat slot 0 as a filler.
2. The `raze`/`late` boosts and forced wars favor the base-kill mod. Use the plain scenario with the same start resources
   for every faction. Start armies and resources then apply equally to vanilla factions [R].
3. Data pack (section 2): state the baseline definition.
4. One match is noise (TESTBED.md:329, README). Fix a sample size before looking: 8 matches per cell is a floor for a
   rank test; fewer shows a gross effect only.

### What to measure

Use rows the game already writes for every AI faction, so vanilla factions are measured the same way:

- Outcome: last-standing or highest score at a fixed game time (60 game minutes by default; 17 real min at x4 =
  60-70 game min, TESTBED.md:19); time of elimination; placement.
- Strength: villages owned, army power and income from `snap` rows (one per faction per game day), `pw`/`en` and `odead`
  losses (the digest source rows, LLM-STEERING.md section 2).
- Combat: units lost vs killed, retreat success, order churn (`order`, `end`, `fight`, `stop`; TESTBED.md:329).
- Logs are keyed by `f`; the scorecard (tools/scorecard.py) and `razecheck.load()` already read them per faction. A vanilla
  faction must still emit `snap`, `order`, `end` rows (layer F stays on).

### Method

Paired by (seed, faction): for each, compare the mod run to the vanilla run of the same faction and seed, then a
Wilcoxon signed-rank on the paired metric. Report effect size and a bootstrap interval, not a p-value alone. Run seeds
in parallel only if the machine allows (one RAM-heavy process at a time); a match is one game process, tests are separate.
Speed `speed` knob and `noRender3d` (TESTBED.md:47-48) shorten each match; verify game seconds per real second from `t`/`g`.

Decisions only the user can make: the baseline definition; whether the secondary 2v2 matters; the sample size and time
cap; whether to fix the Medium slot or use a filler faction.

## Order of work

1. One manual human match (O only) and read the rows. Closes item 1. No code.
2. `goalfeed` lock plus a two-process stress script. Closes the only N-agent bug. About 12 lines.
3. `VANILLA_FACTIONS` switch with layers A, B, C and the helper `vanilla_gate`; then wrappers in D, one file per step
   with `bhash` identity when the set is empty.
4. Pick the data-pack baseline (option 1 or 2), fix the Medium slot, and run the 1-vs-3 series.
5. MCP bridge (section 3) once the plain arms have numbers.

## Progress

Step 3 (2026-12-16), written without a build or test run:

- Done: `VANILLA_FACTIONS` (rules/thresholds.py; a scenario `switches` list of faction kinds), `vanilla_gate` and `gate_tick`
  (rules/vgate.py), layer A (behave.py wraps the tick chain). `testbed/scenarios/vsvanilla.json` lists Atreides.
- Not done, each one `vanilla_gate(fb, b, fac, <label>)` line in a file outside the step's ownership: layer B
  (rules/peace.py `build_peace_gate`, after `JNull fac`, label `end`; `build_treaty_scope`, after `JNull fac`, label `end`),
  layer C (rules/ops.py `build_ops_block` after `JNull fac` -> `g_end`, and its second wrapper -> `o_end`; sdrop's own
  buy / trip wrappers). Layer D: the other files with call-site redirects (army, build, deploy, disc, doctrine, econ, gather,
  join, memory, micro, oppress, orders, orni, pannex, raid, rally, ride, siege, spos, strand, strat, strike, sweep, uhq, worm,
  annex/scoring, heal/*, opsbrain/agents, opsbrain/buying) and the `aimod_aware` call in aware.py install.
- `isai-guard` stays on for every faction (it undoes a testbed `ai true` re-init that would hurt a vanilla faction too).

Step 4 (2026-12-16), written without a build or test run:

- Layer B done: `build_peace_gate` and `build_treaty_scope` call `vanilla_gate` after `JNull fac` (label `end`).
- Layer C done: `build_ops_block` (both wrappers) and `build_ops_gate` (the addOrder op-list strip) call `vanilla_gate_path`;
  `build_sdrop_buy` and `build_sdrop_trip` call `vanilla_gate`. `ops-keep` stays on (it has no faction: a Mission only).
- Layer D done through one mechanism: `vgate.gated` / `gate_site` (and `common._redirect(..., new_ids, arg, path)`). The
  redirected site calls a trampoline that reads the faction from argument `arg` by field `path` and calls the vanilla target
  (through a closure, so no other rule's call-site scan sees a `Call orig`) for a listed faction, the wrapper otherwise.
  About 50 `gate_site` sites and 12 `_redirect` calls, one line each. Empty list: `gated` returns the wrapper, nothing added.
- Left on for a vanilla faction: `isai-guard`, `ops-keep`, `buyx` (army.py), `bpick` (build.py), `gear` log (doctrine.py),
  `oterm` term-probe log (orders.py; its Shuttle keep `skeep` is gated now, and `opick` is gated in oppress.py), `weaten` (worm.py), `aw` scan (aware.py install: it only logs and its
  rows feed the scorecard census), the sweep stub inside the tick chain.
- Decisions for the user: micro and order keeps (`siege-keep`, `order-keep`, `take-keep`, empty / dead resupply, `heal-dead`) are
  gated as behavior, not as crash fixes; `allyStructure` turret stats are gated by the structure's owner (the call has no
  judging faction), so our faction sees a vanilla faction's structures without our turret cover.
