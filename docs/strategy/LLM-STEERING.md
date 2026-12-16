# LLM steering and the event queue

Research and design, 2026-12-16. No code exists for anything marked "proposed". This document extends
[AI-REDESIGN.md](../AI-REDESIGN.md) "Live steering contract" (lines 96-120) and step 9 (lines 136-140). It does not
replace them. [AI-POLICY.md](../AI-POLICY.md) stays binding.

Fact labels: **[M]** measured in this repo's logs or live matches, **[D]** decompiled or read in code or data,
**[H]** hypothesis or proposed number that no match has tested. Outside sources are cited as [S1] to [S10] and
listed at the end. Every proposed number in this document is [H] unless it carries another label.

## Built (2026-12-16)

- **Step 1 sidecar** `tools/steer/` (run: `mod.cmd steer`, how-to in [TESTBED.md](../TESTBED.md) "Steered match"): digest
  builder, event queue, decision ledger, the section 3 and 4 guards (dwell, no return, budget, lock after two misses,
  `noop` default, good-enough bar, named trigger and `expect`), providers `none`, `random`, `claude` behind one
  `decide(digest, events)`, one steered faction per run. Dry-run (replay) only so far: no live match, no API call.
  Dry run over archive `20261216-122625` (1.17 game h, 117,401 rows, 6 s per run), provider `none`, each faction as the
  steered one: 27 to 44 events per game hour (incl. 7 heartbeats), 28 to 39 would-be calls per game hour, digest 566 to
  773 bytes (mean about 650), no call skipped as an unchanged digest. `random` on Atreides: 28 calls, 10 `noop`,
  6 accepted edits, guard rejections `bar` 9 and `budget` 3, 4 hits and 1 miss of 5 reviews, digest up to 1,428 bytes
  with the ledger tail. The reviews are of a goal the game never saw, so the hit rate means nothing yet.
- **Gap: Authority hold** built with `GOAL_HOLD_MAX` 300 (`rules/goals.py` `_hold_open`, row `gfx`
  st `holdend`). Contained change: three fields on the goal's focus record. One difference from the
  proposal: the clock restarts only when the missing qty shrinks, and a hold that ended stays ended for that goal
  (a new revision starts a new hold).
- **Gap: stale view** built with `GOAL_STALE_MAX` 120 (`rules/goals.py` `_observed_fresh`).
  The reject word is `observed`, not `stale`: `stale` is taken by the revision check. A missing
  `observedGameS` is accepted; a non-number is rejected.
- **Not built:** guards in the game (Step 2), the per-domain queues (Steps 3-5), a local provider, `expect` metrics
  beyond `structs armies sol wat win_eta`, the game-written snapshot row (open decision 6).
- **Sidecar limits found while building:** the digest is derived from rows (decision 6 stays open); a village's owner
  is known only from the steered faction's own rows, so `lost` and `target_lost` fire late or not at all for a
  village the faction never logs; `taken` is the owner changing to the faction in its own rows; `gfx` rows exist only in
  a live match, so a replay cannot show a goal running (the dry run fakes the ack).

## Summary

The bot keeps playing the whole game on its own. The LLM is a slow adviser that may change a small, closed set of
preferences: which outcome to pursue, and what goes first in a domain queue. It never issues a command.

Four guards keep a slow or erratic LLM from hurting play:

1. The game validates every edit and can reject it. The LLM's text never reaches a rule.
2. The LLM reads a digest of about 2 KB per faction, never the log. It is called on events, not on a timer.
3. The game enforces a minimum dwell, a change budget and a no-return rule, so a flip-flopping writer gets
   `rejected` acks and the game state does not move.
4. Every edit names the metric it expects to move and a review time. A missed expectation costs the LLM the right
   to edit that domain for a while.

The first step needs no bytecode change. The capture-goal transport is already built and verified live
(`GOALS_READ`, `GOALS_USE`, `tools/rules/thresholds.py:797-805`). Step 1 adds an out-of-game sidecar that builds the
digest, queues events, calls the LLM and writes `goals.json` through the existing `tools/goalfeed.py`.

## 1. Steering interface

### Three layers and their clocks

| Layer | Who | Clock | Decides |
|---|---|---|---|
| Strategist | LLM, outside the game | 5 to 30 real s per reply [H] | goals, stance, queue edits |
| Director | our rules, in the game | `START` 10 game s, `BK_T` 10 game s | posture, target choice, launches, feasibility |
| Reflex | our rules and vanilla | `CHECK` 3 s, `TASK_T` 2 s, `INTEL_T` 1 s, per tick | micro, flee, retreat, claims, order phases |

The lower two rows are the existing layers of AI-POLICY section 2 (`docs/AI-POLICY.md:20-26`) with the clocks of
`tools/rules/thresholds.py:41-42, 524, 769-770` and `tools/rules/bkill.py:32` [D]. The strategist row is new.

Latency decides the boundary. The 20-minute `raze` archive `20261216-102437` ran 3792 game s in 1243 app s, so
3.05 game s per real s [M]. TESTBED measured 3.78 in a `wormtest` match (`docs/TESTBED.md:256`) [M]. A reply that
takes 10 real s arrives 30 to 38 game s after the state it saw. A 30 s reply arrives 90 to 113 game s late, which
is three to four game days at `DAY` 30 s (`bkill.py:33`) [D]. The file transport adds little: each ack came 0.0 to
0.7 real s after its write (`TESTBED.md:257`) [M].

So the LLM may only decide things that are still right two minutes later. Outside work draws the same line.
TextStarCraft II gives the LLM macro actions (train, build, research) and keeps micro in scripts [S1]. SwarmBrain
splits a slow LLM strategist from a "condition-response state machine" for unit reactions, "due to the inherent
latency in LLM reasoning" [S2].

### What the LLM may set

| Channel | Example | Status |
|---|---|---|
| Goal | `capture` village 1304, priority high | built [D], live [M] |
| Goal verbs | `defend`, `pressure`, `recover`, `victory` | not offered: the hook rejects them until each has its own executor (below) |
| Queue edit | research: put `SupportStructures` first | proposed, section 5 |
| Stance | one word from a closed list that biases the director's posture choice | proposed |

**Kinds not offered.** `goalspec.KINDS` lists only kinds with an executor, `capture` (AI-REDESIGN:98: advertise only
implemented verbs). A kind comes back with its own executor, never as a rename of capture:

- `pressure`: pillage / press costs no Authority and leaves a village Devastated 20 days, so it is not an Annex. Its
  executor weights the `strat.py` press candidate choice for an at-war village with `canBeAttacked`, never the Annex
  score or the Authority hold. (An earlier `pressure` weighted the Annex score: a renamed capture.)
- `recover`: the `strat.py` `recover` posture. Untargeted, about the faction.
- `defend`: the target must be our own village (capture rejects one the faction owns, so defend is a separate check).
- `victory`: ambiguous over the three win conditions (military, hegemony, political, economy); it needs the route named.

A capture target under a truce or one that cannot be attacked passes `rules/goals.py` validation and shows as `nocand`
in the weight (it is not an Annex candidate); only a village the faction already owns is rejected (why `target`).

A stance is a named preset, not a number. The director maps it to its own thresholds. Halo 2 reached the same rule
for designers: they pick a style from a small approved library instead of editing parameters, because a free edit
can "leave the AI in such a debilitated state that its behavior appears essentially random" [S4].

### What the LLM may never set

AI-REDESIGN:98 already says it: the provider cannot choose an army, call an engine method, edit a threshold, force
diplomacy or supply coordinates. This design keeps all of that and adds four items.

- Anything at ladder priority 5 or above (`AI-POLICY.md:93-100`): main-base defense, Defense of our structures,
  contest hunts.
- Any timer, cooldown or ratio of AI-POLICY section 4.
- Cast timing of operations. The triggers are tactical (`tools/rules/opsbrain/casting.py`).
- A mission in Engage or Action. An edit applies to free capacity at the next planning boundary
  (AI-REDESIGN:117).

### When the LLM is silent

Nothing happens, by construction. The default director always runs (AI-REDESIGN:120). Every edit carries
`expiresGameS`, and the hook rejects a `set` without one (`tools/rules/goals.py:24`) [D]. Expiry removes the
preference and never cancels an order (AI-REDESIGN:118). A sidecar that crashes leaves at most one edit per channel
that lapses on its own.

### When the LLM is wrong

Three existing limits bound the damage, and one gap needs closing.

- The weight never adds a candidate. A target out of reach or dropped stays out, logged `gfx nocand`
  (`AI-POLICY.md:200`) [D].
- The update is checked field by field, and only numbers and the module's own literals are logged, never the
  file's strings (`goals.py:19-28`) [D]. Prompt text cannot reach a rule.
- A multiplier must never make an illegal or losing launch admissible (AI-REDESIGN:88).
- **Gap: the Authority hold can stall a faction.** Smugglers held Eygah for 15 game minutes, annexed nothing and
  never afforded it (`progress.md:18-20`) [M]. Proposed `GOAL_HOLD_MAX` 300 game s: when the `wait` row's `qty`
  has not shrunk over that time, the hold ends and `aswap` resumes. The goal stays as a plain weight.
- **Gap: `observedGameS` is not checked** (`goals.py:26`) [D]. Proposed: reject as `stale` when game time minus
  `observedGameS` exceeds 120 game s. That bounds how old a view an edit may act on.

### Transport: keep `goals.json`

The file transport is verified for set, replace, clear, duplicate, expiry, oversize, pause and save-load
(`TESTBED.md:255-268`) [M]. Nothing measured argues for replacing it. Two limits matter later:

- `work/goals.json` holds the latest update of each faction (`TESTBED.md:233`) [D]. Queue edits need one record
  per faction and domain. That is a change to the record key in `goals.py`, not a new transport.
- `GOAL_MAX_BYTES` is 4096 (`thresholds.py:800`) [D]. Four factions with five domains at about 250 bytes an update
  is about 5 KB [H]. Raise the cap when a real file comes close, not before.

Outbound, the game writes only `game.log`. A reader outside the game can follow it while the game holds it open:
`tools/goalcheck.ps1` does that with ReadWrite sharing (`TESTBED.md:268`) [M]. So the digest is built outside the
game from existing rows. Whether the game should later write its own snapshot row is open decision 6.

## 2. What the LLM reads

### The log cannot be the input

One 20-minute match wrote 107,270 AIMOD rows of 159 kinds, 33.7 MB (archive `20261216-102437`, counted with a
scratch script) [M]. That is about 86 rows and 27 KB per real second, or roughly 8 million tokens a match at 4
bytes a token [H for the token ratio]. The eight largest kinds are tactical: `uleave`, `fpw`, `micro`, `fightb`,
`whold`, `phase`, `pw`, `dact` make 63% of the rows [M]. AI-REDESIGN:115 already forbids forwarding `aw` rows or
the full log, because `aw` is omniscient and the faction must not see through fog.

Outside work agrees on the method. TextStarCraft II compresses each frame with a rule-based extractor, then
aggregates several frames into one period summary before the LLM sees anything, and it reports that the rule-based
extractor is the one used for speed [S1]. Anthropic's context guidance states the target as "the smallest set of
high-signal tokens" and recommends notes kept outside the context window over a growing transcript [S6].

### The digest

One JSON object per steered faction, built by the sidecar. Budget 2 KB, hard cap 4 KB [H]. Only these rows feed it:

| Digest field | Source row | Cadence of the source | Notes |
|---|---|---|---|
| `econ`: stocks, net rates, free CP | `snap` (`tools/inject.py:636-677`) | one per faction per game day; 508 rows in the match, 277 bytes each [M] | latest value plus the sign of the 5-day trend |
| `posture`, spare force, pressed target | `strat` (`tools/rules/strat.py:647`) | every `START` 10 s; 420 rows [M] | latest only |
| `campaign`: phase, base hp, D, M | `bcamp` `act: state` (`tools/rules/bkcamp/member.py:133`) | every 60 s per faction | latest only |
| `threat`: win ETA per faction, leader | `bthreat` (`tools/rules/bkill.py`) | 248 rows [M] | public numbers, same for every AI |
| `doctrine` mode | `dmode` | on a switch; 11 rows [M] | |
| `missions`: kind, target, phase, armies | `order`, `phase`, `end`, `stop` | 1093 orders, 1065 ends [M] | open orders only, at most 6 |
| `targets`: id, name, score, eligible verbs | `ascore`, `gfx` | 395 `ascore` rows [M] | top 5; the only ids a goal may name |
| `losses` | `odead` | 72 rows [M] | count in the last 300 game s |
| `goals`: revision, status, blocker | `gack`, `gfx` | per update | `accepted`, `wait(need, qty)`, `done` |
| `budget` | sidecar | | edits left in this window, locked domains |
| `ledger` | sidecar | | the last 8 decisions, section 3 |

The scorecard (`tools/scorecard.py`) reads the same rows after a match. The sidecar should reuse its parsers
(`tools/aireport.py`, `tools/logdata.py`) and the log contract (`docs/LOG-CONTRACT.md`), so an unknown row fails
the build, not the match.

The digest for fog-sensitive facts uses only what the faction's own rules logged about its own state and its own
candidate targets. It contains no row about another faction's armies.

### The event queue

The sidecar turns rows into events and calls the LLM only when the queue is not empty. No timer streams state.

| Class | Events | Why it wakes the LLM |
|---|---|---|
| P0 | a goal reaches `done`, `failed` or a hold past `GOAL_HOLD_MAX`. Its target became invalid. War or truce. The base-kill leader changed or became urgent. | a commitment ended or its premise changed |
| P1 | posture changed and held 60 s. Campaign phase changed. A village was lost or taken. Three or more `odead` in 60 s. A net rate below 0 for 3 game days. `buyx` for 5 minutes. No Military order for 300 s with spare force above 0. | a measured gap |
| P2 | heartbeat every 600 game s | catches what no event names |

Queue rules, all [H]:

- At most one call in flight per faction. Events that arrive meanwhile wait.
- Events are keyed by kind and subject. A newer event with the same key replaces the older one.
- The sidecar waits 20 game s after the first event so that related events arrive in one call.
- The minimum gap between two calls for one faction is 60 game s. P0 may cut it to 20.
- The queue holds 16 events. When it is full, it drops the oldest P2, then the oldest P1.
- If the digest hash equals the hash of the last call and no P0 or P1 event is queued, there is no call.

Halo 2 used the same shape inside the game: an event handler adds a short-lived "stimulus" to the decision
structure, instead of every behavior polling for the condition [S4]. F.E.A.R. replans when the world invalidates
the current plan, not on a clock [S9].

Each call is stateless. It gets a fixed rules prompt, one digest, the queued events and the ledger. Expected size
is about 1,500 input tokens after the cached prompt and under 300 output tokens [H]. A 60-game-minute match
should need 20 to 40 calls per faction [H]. Step 1 measures both.

## 3. No flip-flop

### What the bot already does

Commitment is policy principle 5: "A decision holds until a declared trigger fires" (`AI-POLICY.md:11`). The
numbers exist [D]:

- Posture is held 60 s (`AI-POLICY.md:22, 305`).
- A doctrine mode must be the candidate for `CAND_T` 120 s, then stays `SET_HOLD` 600 s. Fremen had re-geared 20
  times before that rule (`tools/rules/doctrine.py:34-38`).
- A press lasts at most `PRESS_MAX` 240 s, and a dropped target waits `PRESS_RETRY` 120 s
  (`thresholds.py:651-652`).
- A claim tie keeps the incumbent (`OWNER_TIE`, `thresholds.py:782`).
- A goal revision must exceed the last accepted one (`goals.py:22`).

Raze-target flips under a minute fell from 6 to 3 to 1 once the field target outlasted fog (`progress.md:9-12`)
[M]. So this repo already has evidence that a hold time fixes flips.

### Why an LLM needs more than that

An LLM asked again tends to change its answer. In the FlipFlop experiment ten models flipped their answer 46% of
the time after a bare "Are you sure?", and accuracy fell 17% on average [S7]. Every extra call on an unchanged
state is such a challenge. Section 2's "no new event, no call" rule removes most of them. The game must still
enforce the rest, because the sidecar is the untrusted side.

The game-AI literature gives three devices, and all three fit [S8]: add weight to the action already running, add
a cooldown after a decision, or decide only when the current action has ended. Halo 2 gives the previous tick's
winner a bonus for the same reason [S4]. Plan-repair research measures the value directly: adapting the existing
plan keeps more of it than planning again from scratch, and that stability is worth having [S10].

### Rules the game enforces (proposed)

New `gack` reject reasons: `dwell`, `flip`, `budget`, `trigger`, `stale`. All times are game seconds and all are
[H].

| Decision | Minimum dwell | May change earlier only when |
|---|---|---|
| Capture goal target | 180 | the goal is `done`, the target is invalid, or the hold ran past `GOAL_HOLD_MAX` |
| Goal with a mission in Engage or Action | until the mission ends | never from outside |
| Stance | 300 | the director itself went to `defend` or `recover` |
| Unit doctrine style | 600 (`SET_HOLD`) | never |
| Research queue edit | 600 | the item finished or cannot start |
| Operation loadout preference | 300 | the op was cast |
| Building preference | 300 | the village changed owner |
| Campaign pin | 900, and only between two gos | the leader changed |

- **Incumbent bonus.** A replacement inside the dwell is rejected `dwell`. After the dwell, a replacement must name
  a `trigger` from the event list of section 2. The game checks that the named condition holds where it can read
  it (target invalid, goal status, posture). Without one it is rejected `trigger`.
- **No return.** A target or item that the same faction's LLM dropped is rejected `flip` for 600 s. This is
  `PRESS_RETRY` applied to the LLM. It stops the A, B, A pattern outright.
- **Cost shown.** The digest lists what a change would discard: armies already walking, Authority already saved
  (`gfx wait` `qty`), research days already spent. The LLM cannot weigh a cost that it cannot see.
- **Stale views.** The `observedGameS` check of section 1.

### Decision memory

The sidecar keeps a ledger file per match and faction, and the digest carries its last 8 entries:

```json
{"rev": 12, "g": 910, "domain": "goal", "edit": "capture 1304 high",
 "trigger": "evt:posture-expand", "why": "cheapest neutral next to Arrakeen",
 "expect": {"metric": "villages", "dir": "up", "by": 1, "reviewGameS": 1510},
 "status": "active", "outcome": null}
```

The `why` text stays in the sidecar. The game logs numbers and enums only. The ledger is the LLM's memory, so a
call does not need the earlier conversation. Voyager stores what worked as reusable skills and checks each attempt
with a self-verification step before it counts [S3]. The ledger's `outcome` field is that check, done by the
sidecar from the digest instead of by the model.

## 4. No endless fiddling

The "parking" failure is an agent that keeps adjusting a state that is already good enough. Four rules stop it.

### "No change" is the default reply

The reply schema has `noop` as its first option, and the prompt states that a faction whose metrics are inside
their bands needs no edit. The sidecar reports the `noop` share. A healthy run should show most calls ending in
`noop` [H]. The Sims Medieval rule from [S8] applies to goals: while a goal is `active` and progressing, there is
nothing to decide, so its progress rows raise no event.

### Good-enough bars

An edit in a domain is accepted only while that domain's bar is missed. The sidecar checks the bar from the
digest. All values [H]:

| Domain | The default is good enough when |
|---|---|
| Goal | one goal is `active` or `wait` with `qty` shrinking |
| Research | a development is in progress |
| Units | free CP is 0 or `buyx` is silent |
| Building | no `bstall` ban is live and net Water, Plascrete and Solari are not negative for 3 days |
| Operations | a wanted op is held or being bought |
| Campaign | the phase advanced within the last 600 s, or no plan is live |

### Change budget

Per faction and 600 game s window: 2 goal changes, 1 stance change, 2 queue edits per domain, 4 edits in total [H].
The game counts accepted edits and rejects the next one as `budget`. A `clear` is free, so the LLM can always step
back to the default. The digest shows the budget left.

### Every edit names its metric

An edit must carry `expect`: a metric from the digest, a direction and a review time. The sidecar rejects an edit
without it before writing the file. At the review time the sidecar reads the metric and writes `hit` or `miss`
into the ledger.

- After a `hit`, the item is closed. Further edits to it need a new event.
- After two `miss` outcomes in a row in one domain, that domain is locked for 900 s and runs on its default.
- An edit that would leave the effective plan unchanged is rejected. The hook already answers `duplicate` for the
  same revision and content (`goals.py:17-19`) [D].

The first rule is the stop condition the parking agent lacks. The second removes the LLM from a domain where its
predictions fail, which is the measured form of "it is only adding noise there".

## 5. Per-domain queues

### What exists

| Domain | Vanilla [D] | Our rules [D] | A real queue today? |
|---|---|---|---|
| Research | `AIController.startDevelopment` (f@8280) drains `AIController.researchQueue` first. An entry that cannot start is dropped. With an empty queue it scores every unresearched development with `HScoring.developments`, picks by weight among the top 4, 3, 2 or 2 by difficulty, and queues the pick with its `requires` chain (`docs/REVERSING.md:146`, decompiled again today). `checkDevelopments` (f@8258) handles patents and blackouts only. | One `aiWeights` entry in `patches/data.json:236` (not inspected for this document). No rule. | Yes, in vanilla |
| Building | `BuildingManager.checkBuildings` scores (village, building) pairs and picks by weight. `addBuildRequest` (f@8652) keeps one request per village in `requests` and can reserve resources. | `econ-score`, `water-rank`, `bstall` bans (`tools/rules/econ.py`), turret steering and `tdem` (`tools/rules/build.py`) | No. Score-driven, one request per village |
| Units | `ResourceManager.checkCommandPoint` calls `AIUnits.buyUnit`, which picks among the top 2 of `HScoring.buyableUnits`. `requestUnitRecruitment` (f@8240) buys after a counter fills. | `army.py` (fill CP, `mp-gate`, hero), `doctrine.py` (`dpick` tables parsed from `docs/strategy/DOCTRINE.md`, `dmode`) | No. One pick per buy |
| Operations | `Spying.checkOperations`, `tryLaunchOperation`, `checkAgentAssignments` | `ops-block`, `ops-strip` (`tools/rules/ops.py`), loadouts, ordered cast triggers, agent steering (`tools/rules/opsbrain/`) | Partly. Loadouts are a ranked list (`OPS_W` 100 minus `OPS_W_STEP` 15 per rank, `thresholds.py:326-327`) |
| Missions | gauges, `tryAction`, `HScoring.structures`, `tryArmyAction` (`REVERSING.md:76, 115`) | director postures, raid, hunt, rally, claims, the shadow task board | No. Score-driven; goals already weight it |
| Campaign | none | `bkill.py` threat table and shared leader, `bkcamp/` phases, the build-time `campaignTarget` pin (`TESTBED.md:65-69`) | No. One shared plan |

Only research is a queue in the engine. The other domains choose by score each time. For them "queue edit" means a
bounded score change with an expiry, the same mechanism as `GOAL_W` (`thresholds.py:803`). The design does not
build five new queue engines.

### Default plan per domain

The bot runs these with no LLM. Research is the one new piece.

- **Research (proposed).** A per-faction ordered list in `docs/strategy/`, parsed at build time the way
  `doctrine.py` parses `DOCTRINE.md`. When `researchQueue` is empty, a rule fills it with the next list item and
  its full `requires` chain, because vanilla drops an entry that cannot start [D]. With no list, vanilla's scored
  pick stays.
- **Building.** Vanilla's score plus `econ-score`, `water-rank` and turret steering, as today.
- **Units.** The doctrine table for the current mode, as today.
- **Operations.** The loadout ranking and the ordered triggers, as today.
- **Missions.** The director's posture ladder and vanilla's gauges, as today.
- **Campaign.** The threat table picks the leader, and the phases run on D and M, as today.

Regularizing toward a trusted default is how the Diplomacy line of work kept a planner close to human play: its
planning step maximizes reward under a penalty for leaving an anchor policy [S5]. Here the default plan is the
anchor, and an override is a bounded departure from it.

### Override format

One update shape for every domain, a version 2 of `goalspec.UPDATE`. The first six fields are today's:

```json
{"v": 2, "match": "<gsess token>", "faction": "Atreides", "revision": 13,
 "observedGameS": 910, "expiresGameS": 1510,
 "op": "edit", "domain": "research",
 "edit": {"verb": "insert", "item": "SupportStructures"},
 "trigger": "bthreat-urgent",
 "expect": {"metric": "base_dmg", "dir": "up", "reviewGameS": 1500}}
```

| Verb | Meaning | Research | Score-driven domains |
|---|---|---|---|
| `insert` | do this next | put the item and its `requires` chain at the queue front | raise the item's score to lead, like `GOAL_LEAD` |
| `reorder` | prefer this | move within the default list | multiply the score, like `GOAL_W` normal |
| `pin` | keep this | do not let the default replace it | keep the current choice through the next pick |
| `veto` | not this | skip the item | drop the item from the candidates |
| `clear` | back to default | remove the override | remove the override |

Items come from a closed list per domain: development ids, building kinds, unit kinds or doctrine styles, mission
ids, village ids. An unknown item is rejected, as `target` is today.

### Conflict rules

1. Order of authority: legality and safety, then ladder priority 5 and above, then running commitments, then the
   LLM override, then the default plan. An override never outranks the first three.
2. Among overrides on one item: `veto` beats `pin`, `pin` beats `insert`, `insert` beats `reorder`.
3. One live override per faction, domain and item. At most 3 live overrides per domain [H].
4. A newer revision replaces an older override only after the dwell of section 3.
5. An item that cannot start does not block the queue. The rule skips it, logs the blocker, and tries it again
   until expiry. This is the `gfx wait` pattern with `GOAL_HOLD_MAX` applied.
6. Two domains that want the same resource do not negotiate. Vanilla's reservations decide
   (`AIController.reserve`, `ResourceManager.addReserve`) [D names only; behavior not decompiled].
7. The campaign's shared state belongs to the coalition. One faction's LLM may veto its own membership. It may not
   change the leader or another member's plan.
8. Expiry or `clear` removes the preference. Neither cancels anything in flight.

## 6. Phased path

### Step 1: capture goals through a guarded sidecar (one live match, no bytecode change)

**Built 2026-12-16, not yet run live** (see Built above).

Build `tools/steer/` outside the game: a `game.log` follower, the digest builder, the event queue, the ledger, the
LLM call and the section 3 and 4 guards, enforced in the sidecar for now. It writes through `tools/goalfeed.py`.
Channel: `capture` goals only. One faction is steered. The other AI factions are the control in the same match.

A second provider must exist from day one: a random one that picks any eligible target under the same guards.
AI-REDESIGN:136 already requires that the same accepted input gives the same local decision for any provider.

Pass conditions for the one match:

- The digest stays under 4 KB, and the call count and tokens per match are recorded.
- The time from event to `gack`, in game seconds, is recorded. It tests the 120 s staleness bound.
- No edit reaches `goals.json` inside a dwell or beyond the budget.
- Every accepted edit has an `expect` and a recorded `hit` or `miss`.
- At least one goal runs `accepted`, then `wait` or `boost`, then owned. The log shows 0 `trap` rows and the strict
  log check is clean.

This is useful by itself. It shows whether an LLM can pick a village that the faction then takes, and what a
match costs in calls.

### Later steps

| Step | Adds | Needs |
|---|---|---|
| 2 | The guards move into the game: `gack` reasons `dwell`, `flip`, `budget`, `trigger`, `stale`, and `GOAL_HOLD_MAX`. A bad or hostile writer can no longer thrash the game. | bytecode behind a switch, probes on both boots |
| 3 | The research domain: default list, queue fill, `insert` and `veto`. One record per faction and domain. | step 2; the cheapest real queue because vanilla has it |
| 4 | Goal verbs `defend`, `pressure`, `recover`, `victory` (each needs its own executor, see Kinds not offered) and the stance channel | director feasibility reports per verb |
| 5 | Unit doctrine style, operation loadout preference, building preference | bounded score hooks at the existing wrappers |
| 6 | Campaign pin at run time. A game-written snapshot row with eligible targets and verbs replaces the derived digest. | open decision 6 |

### How to prove the LLM helps

Compare three arms on the same scenario, seed, speed and build (`TESTBED.md:282`: "one match is noise"):

1. the bot alone,
2. the bot with the LLM,
3. the bot with the random provider under the same guards.

Arm 3 is the test for noise. If the LLM does not beat random valid edits, its edits carry no information.

Outcome metrics come from the scorecard: villages at the end, siege success rate (baseline 77% over 686 sieges,
`progress.md:362-364`) [M], armies dead on Military orders, net Solari, and the faction's win ETA from `bthreat`.

Steering metrics come from the ledger and the acks:

- expectation hit rate, per domain, against arm 3's hit rate,
- share of calls that end in `noop`,
- rejected edits by reason (`dwell`, `flip`, `budget` show how hard the LLM pushes on the guards),
- accepted changes per 600 game s,
- seconds spent in an Authority hold,
- calls and tokens per match.

Proposed promotion bar [H]: over at least 5 matched seeds, arm 2's hit rate is above arm 3's, and arm 2 is not
worse than arm 1 on villages, siege success and armies lost. A domain that fails the bar keeps its default plan.

## Open decisions for the user

1. **Who is the LLM for?** An AI opponent that plays better, or an adviser for the faction the player took over
   with Tab? The digest must respect fog in the first case. The second case changes what "helps" means.
2. **Which model and where?** A hosted model costs money per match and needs the network. A local model on the
   RTX 4070 Ti SUPER shares the GPU with the game. TextStarCraft II ran a fine-tuned 1.8B model in 4 GB of GPU
   memory at the level of a Gold player [S1].
3. **How many factions are steered at once?** One steered faction gives a control group inside each match. Four
   steered factions quadruple the calls.
4. **Are closed stances enough, or do you want numeric knobs?** This document recommends no numeric knobs, per
   AI-REDESIGN:98.
5. **The proposed numbers.** Dwell 180 to 900 s, budget 4 edits per 600 s, hold cap 300 s, lock 900 s. Accept them
   as starting values to tune from step 1, or set others.
6. **Digest source.** Derive it outside the game from existing rows (no game change, more parsing), or add a
   game-written snapshot row (one new emitter, fog handled at the source).
7. **Research default list.** Who writes the per-faction order in `docs/strategy/`, and does it ship without the
   LLM as a plain bot improvement?
8. **May the LLM touch the campaign at all?** The coalition is shared state, and the base-kill rule is "no
   flip-flop" (`bkill.py` docstring).

## Sources

Each entry says how much was read on 2026-12-16.

- [S1] Ma et al., "Large Language Models Play StarCraft II: Benchmarks and A Chain of Summarization Approach",
  arXiv 2312.11865. Read: parts of sections 3 to 7 and of appendices B and F in the HTML version. Facts used: macro actions for the
  LLM and scripted micro, rule-based single-frame summarization, multi-frame summarization, the action queue,
  11 of 20 (GPT-3.5) and 12 of 20 (GPT-4) wins against the level 5 built-in AI, and the prompt change that moved
  the level 5 win rate from 0% to 50%.
- [S2] Shao et al., "SwarmBrain: Embodied agent for real-time strategy game StarCraft II via large language
  models", arXiv 2401.17749. Read: abstract only.
- [S3] Wang et al., "Voyager: An Open-Ended Embodied Agent with Large Language Models", arXiv 2305.16291. Read:
  abstract only.
- [S4] Isla, "Handling Complexity in the Halo 2 AI", GDC 2005, on gamedeveloper.com. Read: the sections on
  dithering, stimulus behaviors, memory, and orders and styles.
- [S5] Bakhtin et al., "Mastering the Game of No-Press Diplomacy via Human-Regularized Reinforcement Learning and
  Planning", arXiv 2210.05492. Read: abstract only. This is the planning work behind CICERO. The CICERO paper
  itself (Science, 2022) was not read and is not cited for any claim.
- [S6] Anthropic, "Effective context engineering for AI agents". Read: the sections on context rot, compaction,
  structured note-taking and sub-agents.
- [S7] Laban et al., "Are You Sure? Challenging LLMs Leads to Performance Drops in The FlipFlop Experiment",
  arXiv 2311.08596. Read: abstract only.
- [S8] Graham, "An Introduction to Utility Theory", Game AI Pro, chapter 9. Read: section 9.7 "Inertia".
- [S9] Orkin, "Three States and a Plan: The A.I. of F.E.A.R.", GDC 2006. Read: the passages on re-planning and
  working memory.
- [S10] Fox, Gerevini, Long and Serina, "Plan Stability: Replanning versus Plan Repair", ICAPS 2006. Read:
  abstract only.

Not read, so not cited: Kinny and Georgeff, "Commitment and Effectiveness of Situated Agents" (IJCAI 1991). The
only copy found was a scanned PDF with no text layer.

Repo evidence gathered for this document on 2026-12-16: `mod.cmd find` over `logic.ai.*` names, `mod.cmd dec` of
`AIController.checkDevelopments`, `AIController.startDevelopment`, `AIController.requestUnitRecruitment` and
`BuildingManager.addBuildRequest`, and a row count by kind over archive `20261216-102437` (scratch script, not
kept in the repo).
