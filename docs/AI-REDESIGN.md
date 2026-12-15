# AI redesign: keep the objective, adapt the execution

Skirmish testbed roadmap. The starting diagnosis refers to commit `85541ef` on build 26131664. See [current work](../progress.md) for implementation and verification on build 26892463. [Policy](AI-POLICY.md) and [shared decisions](ARCHITECTURE-PLAN.md) remain binding. The proposed changes to launch ranking and interruption handling need explicit documentation when enabled.

**Start with one capture that survives a worm warning.** If six armies are heading to Lardah and two are exposed, four keep doing useful work. The two can take different paths and still belong to the capture. If they cannot arrive in time, the commander checks whether four suffice. A second objective, an LLM update or a combat callback cannot silently redirect the six.

Success means more completed objectives with less lost army value, less time walking the wrong way and bounded decision cost. Minimizing worm deaths alone rewards an AI that never crosses sand.

## Starting diagnosis at `85541ef`

- **An army's job and its current command are conflated.** In [tasks.py](../tools/rules/tasks.py) and [common.py](../tools/rules/common.py), `tkp/tkt` answer “is there a higher priority?” Equal priority passes. Priority 65 can mean rally or campaign muster. This cannot identify which mission is renewing. [Muster](../tools/rules/bkcamp/muster.py) skips fighting armies before renewal, writes membership before checking success and does not branch on that claim result in the muster loop. An eight-second timeout becomes a decision about who owns an army.
- **Several places can change movement.** [The tick chain](../tools/behave.py) runs worm flee and release before campaign, hunts, rally, strike and gather. Vanilla picks, march and combat callbacks also run. [worm.py](../tools/rules/worm.py) owns general command helpers used across the mod, yet its own escape issues a separate raw Move and stamps `wfled` regardless of the result. The generic Move helper likewise stamps `ourmv` without testing success. A command attempt, an accepted action and physical progress are three different events.
- **A timestamp is a poor description of an interruption.** A new flee timestamp permits another release. Release can read Regroup steps during Engage and has no original order identity. Other order kinds can be cancelled outright. Units can converge on the same rock or flee in parallel across open sand. A long hold or a shorter cooldown cannot resolve those choices.
- **Shared scoring exists but cannot allocate armies.** [board.py](../tools/rules/board.py) is in shadow mode, stores one entry per target and estimates contention by proximity. Two actions on a village can disappear into one entry. [forecast.py](../tools/rules/forecast.py) counts an explicit unit list in full. An army can belong to a plan and still miss its deadline. [strat.py](../tools/rules/strat.py) picks a posture and focus, while the campaign and other rules have their own launch paths. Changing one score cannot reliably steer all three.

[The Lardah regression](../validation/lardah-capture.json) and [exposure data](../validation/worm-exposure.json) give a first benchmark. Pillage 17331 reached Engage at 933.01 game seconds. Six Harkonnen armies generated 41 Lardah recovery Moves in the 930–976.04 window. Army 1952 alone had nine. At 975.64 three died together, at most 13.879 units apart. A different archive records five Atreides deaths at one timestamp, at most 8.891 apart. Both clusters fit inside a bite centered on any member. The records lack attack IDs and prior trajectories. They cannot establish that a specific dodge would have succeeded. Lardah was eventually captured.

## The smallest useful architecture

Keep Python as the HashLink code generator. Run the decisions in game. Keep vanilla pathfinding, order construction, fight micro and economic execution wherever they work. Make the boundary between choosing a job and executing it explicit.

1. **Observe once per decision pass.** Extend `world`, `intel`, `travel`, `value` and `forecast`. Read faction-visible facts and live own orders. Use actual order membership, never `Unit.aiOrder`. Index army → active order and phase, recent movement and supply. Copy forecast sides immediately with a validity bit. A failed query and a genuinely empty defense currently share a sentinel. Preserve existing behavior for unmigrated callers.
2. **Choose priorities.** The built-in director produces a small set of goals. A human, script or LLM uses the same contract below. The director reports feasibility and chooses how to satisfy each goal. Tactical decisions never wait on a provider.
3. **Choose commitments.** Existing rules propose tasks. Extend the board to compare feasible bundles of specific armies before dispatch. A mission owns a target, a success condition, chosen members, a deadline and a fallback. It can span several vanilla orders. One campaign can coordinate several missions, with each faction retaining control of its own members.
4. **Execute with one decision per army.** The mission delegates to a vanilla order, combat micro or a mod action. A temporary interruption can borrow movement. Only the mission decides to abandon the objective. Commands already making progress cost nothing to keep.
5. **Observe effects.** Record what the engine accepted, where the army went and what changed at the objective. Feed failed routes, losses and missed deadlines back into the next decision.

### State and invariants

Use small typed accessors over existing ObjectMaps, following [bkstate.py](../tools/rules/bkstate.py). Keep a single authoritative record for each fact. Avoid adding another set of per-rule locks.

- `Mission(id, faction, kind, target, generation, phase, members, deadline, success, abort, goalRevision)`. Generation changes when the assignment or underlying order is replaced. A phase transition invalidates phase-specific commands. The mission survives a change of waypoints.
- `Assignment(army, missionId, generation, priority, renewedAt)` extends `tasks`. Only the same live owner renews. A tie keeps the incumbent. A higher legal preemption must check the cost of breaking the **whole** vanilla order, release the previous owner explicitly and invalidate pending sends. Preserve main-base defense and the existing priority ladder. Never silently steal one member before Action.
- `Interruption(army, causeId, ownerGeneration, state, escapePoint, lastProgress, clearSince, reviewAt)` describes who may move temporarily. It has no authority to cancel an order, change a target or transfer ownership. A replacement mission inherits current physical danger but none of the old recovery actions.
- `Command(army, ownerGeneration, phase, source, action, targetOrPoint, reason)` is an intent until accepted. Remember the last accepted action and observed result separately. Use stable IDs for telemetry and ties, live objects for engine calls. Scope all state to the match and faction. Clear on death, order end, handover, load or match reset. Sweep abandoned entries and nested references.

Every two game seconds reconcile live memberships and renew confirmed commitments **before** testing whether an army can act. Fighting, boarding and evading can block a send while preserving membership. Release on terminal conditions. Use the existing TTL for missed updates, with a live-order check before reassignment. Expired direct missions without a live owner become free. Never renew a dead mission from an old claim alone.

### How a decision becomes a command

Within the mod pass collect proposals, then resolve and send. At synchronous vanilla hooks, consult the same current authorization immediately. Do not defer callbacks that require a return value. First cover the known AI sites, leaving player actions and unclassified engine traffic untouched.

1. Reject stale generations, illegal targets, wrong factions and impossible actions. Defer to engine control during transport or other uninterruptible states.
2. Authorize the current mission and its delegates. Evaluate local safety against the actual competing movement, including retreat. Keep an existing retreat that already clears danger. Otherwise pick a safer step toward the retreat and leave the retreat decision intact. Permit normal fight micro when the mission delegates combat and no emergency movement is active.
3. Keep an equivalent accepted action while it progresses. Compare targets by ID and points with a tolerance. Reissue only for changed circumstances, failed execution or measured lack of progress. Record the rejection reason. A refused Move must not start a hold.
4. On release, ask the **current** executor for its next step. Never replay a saved coordinate. On a trap or unknown state abandon speculative writes and leave vanilla in control. A failed optional policy cannot disable an army.

The command gateway owns `_move_to`, `_do_on`, point validation and `dact`. It must also cover mod calls to `addOrder`, `stop` and `removeUnit` through explicit ownership checks. A deduplicator alone cannot prevent an unwanted order cancellation.

## Sandworms as the first complete behavior

### What the engine actually does

Both backup boot variants agree on [the hit test](REVERSING.md). The effective and original data agree on these defaults. Resolve constants by name for subsequent builds.

- Several units can be marked by the same worm. At attack time it selects the closest marked unit, checks distance **≤ 40** and eligibility, then centers the bite on that unit's current position. It can end up selecting a different unit from the one that first triggered a warning.
- The collateral radius is **strictly less than 15**. An unmarked, non-flying, non-transported unit on sand can be hit. Rock removes this exposure. A zone that prevents targeting does not by itself guarantee immunity to a bite centered across the border. Dodge may save a military unit.
- The nominal pre-attack interval is 5–10 seconds plus modifiers. The first AI warning can arrive partway through it. Do not assume five seconds remain. The 150-unit hold radius is a policy parameter, unrelated to the bite footprint.

**Policy choice.** Try to save every unit at low cost. When escape is impossible, separate vulnerable neighbors and accept residual risk to an isolated unit if diverting more forces would hurt the mission without improving survival. Never designate bait. The worm can retarget. A hero, sole occupier or indispensable siege unit deserves more protection than a replaceable straggler.

### One local decision per warning

Run at the existing one-second cadence. Use the current own-unit warnings and faction-permitted observations. Group by worm identity across friendly orders. Include unmarked nearby ground units and crossing paths. Merge overlapping threats for movement decisions. Each army gets one result. Keep harvester recall, Fremen harvesting behavior and worm riding as distinct engine paths.

1. **Predict the next few steps.** Start with current movement. For each plausible bite center, estimate exposed units at short horizons using observed displacement, speed, current heading and terrain. Include known nearby nonfriendly centers when observable. A distant safe endpoint is weak evidence if the next step stays in the cluster. When motion is unknown, assume no progress until observed.
2. **Generate a small choice set.** Keep course, reach nearby walkable rock, continue forward on a different line, peel left or right, or move away. Prefer points that also advance the mission. Sample closer than the current 20-unit first ring. Recheck terrain after path-grid snapping. Discount detours into enemy fire, supply failure or another worm. Treat unreachable points as failures.
3. **Coordinate positions.** Reserve the routes of units already escaping safely. Assign the least flexible and most valuable units first. Try alternate directions for the others in stable ID order. Evaluate separation along the path and at the destination. Many armies can share solid rock if they get there safely. Never feed an entire group through the same patch of dangerous sand simply because it leads to the nearest rock.
4. **Compare against doing nothing.** For each plausible center sum the shared army value of vulnerable friendlies in its footprint. Compare the worst exposed value and count, then arrival delay, supply, combat risk and number of changed commands. Exclude choices that break essential mission constraints if a viable alternative exists. If all choices leave one equally exposed unit, preserve the useful route. If a safe escape for it exists, take it. Use a single bounded repair pass for unresolved pairs.
5. **Act only on improvement.** Track accepted movement and actual separation. Replan on stall, worsening exposure, changed threat or rejected move. Avoid swapping lanes on successive checks. Once clear, rejoin when the next segment is safe. Require two clear samples initially to avoid immediate reversal, with immediate continuation on a verified safe route. A timeout forces a route or mission review, never a blind return across the same sand.

For a bite centered on one of our units, pairwise spacing above 15 plus movement uncertainty protects its neighbors. An outside center can catch two units up to almost 30 apart. Test those centers explicitly. Enforcing 30 everywhere would fragment the army. At speed 6, two co-located units moving oppositely need about 1.25 seconds to reach 15 separation under ideal motion. A nearby rock 40 away needs about 6.7 seconds. This is why a short split can beat a long run to shelter.

### Resume by live phase

- **Regroup** — Keep membership. If idle and still on the same valid order, resume only the current valid walk step once. Leave shuttle, ride and synchronization steps to vanilla. If one evader blocks the group, use the existing siege-engage readiness test on arrivals. If insufficient, wait safely up to the mission deadline.
- **Engage** — Clear the movement override. Vanilla resumes `order.action` for idle members. Do not read `unitPaths`. Check for a stuck escape Move before assuming an army is idle.
- **Action** — Maintain occupation and essential contributors. Avoid moving the last occupier on safe ground. Only the mission may detach a member after verifying that the remainder can finish and that detachment is needed. Never assume a removed army can be appended again.
- **Direct campaign, defense, patrol, discovery or resupply** — Recompute the next step from the current objective. For each vanilla order type, prove a march override works before retiring its old cancel path. If an engine order must end, its owner handles one explicit stop and rebuild from the surviving members. No stop on each warning.
- **Death, changed owner, ended job, truce or captured target** — Discard obsolete recovery. Recompute arrival strength once after material changes. Continue if sufficient, otherwise stage, reinforce through a separate task or withdraw using current forecast rules. Preserve the existing enter/keep gap. Do not trickle survivors into a lost fight.

## Make the macro AI useful without a model

On the existing 10-second strategic pass, and on material events at the next safe pass, answer three questions in order.

1. **What must be protected?** Reserve feasible home defense, recovery and committed mission needs. Track scarce capabilities such as siege damage, transport, supply and replacement manpower. Read the shared economy model. Do not promise the same reserve to multiple plans.
2. **What outcome matters next?** Compare a few concrete objectives from the existing director, campaign, raids, hunts and economy. For capture, success is ownership. For relief, success is ending the threat with the village held. For a base assault, measure sustained HP loss, supply remaining and a viable withdrawal. A cast or attack order is an intermediate action. Keep one primary objective per force and make support tasks reference it.
3. **Can we deliver enough force in time?** Extend the board key to faction, kind, target and mission context. Producers post candidates without sending. Filter eligible armies by assignment, health, supply, route and arrival deadline. Pass only eligible arrivals to the shared forecast. Read partner credit once. Rank feasible bundles with the existing value/time/risk score, treating its interpolated ratio as a heuristic, not a calibrated win probability. A goal can adjust the value of a feasible outcome within bounds. Never let a multiplier make an illegal or losing launch admissible.

Greedily allocate in priority and score order with stable ties. For each task, take the cheapest suitable arrivals that clear the entry gate and capability requirements. If the task fails, release all tentative reservations in the same pass. Recheck eligibility just before launch and verify actual engine membership afterward. If the engine partially commits, reconcile the real order and recover through its owner. Never dispatch the remaining armies as a second accidental mission.

For synchronous vanilla picks, precompute short-lived permissions and check the actual returned set. A surprise candidate can run through the existing guarded path against free armies while migration is incomplete. Measure missed opportunities. Running missions continue until success, a legal emergency, loss of viability or a declared deadline. No repeated auction of the same committed force.

**Example.** A village is strategically important but the faction lacks Authority. The director reports the blocker, reserves the needed resource through the existing economy levers if supported, and keeps troops supplied nearby only if useful. It must not substitute Pillage for Capture. When the blocker clears, recheck diplomacy, threat, travel and affordability. The same goal works with no model attached.

## Live steering contract

A goal expresses an outcome. The provider cannot choose an army, call an engine method, edit a threshold, force diplomacy or supply movement coordinates. Initial vocabulary: `capture`, `defend`, `pressure`, `recover`. Advertise only implemented verbs and eligible targets. Define success for pressure as reducing a specific opponent's position through permitted offensive tasks over the goal window. Recover prioritizes replenishment and reduces discretionary launches until readiness recovers. Add economic goals only when the director can report progress and an executor exists.

**First live slice:** one optional external focus per opted-in AI faction. The following is an illustrative replacement of that focus, using a target ID from the current match snapshot.

```json
{
  "v": 1,
  "match": "example-7",
  "faction": "Harkonnen",
  "revision": 12,
  "observedGameS": 910,
  "expiresGameS": 1090,
  "op": "set",
  "goal": {"kind": "capture", "targetId": 1304, "priority": "high"}
}
```

- **Snapshot out.** Include match token, game time, faction, last accepted revision, current objective, status, blockers, available resources and readiness bands, visible or legitimately remembered targets with IDs, age and feasible verbs. Export a small allowlist from the faction's world model. Never forward raw omniscient `aw` rows or the full game log to a model.
- **Input in.** One local adapter serializes manual, scripted or model proposals. Validate schema, bounds, AI ownership, current match, snapshot age, monotonic revision, target visibility or valid memory, target type and diplomacy. Unknown fields or verbs fail closed for the request. Repeating an identical revision returns its previous acknowledgment. Reject changed content under the same revision. A higher revision with `op: "clear"` and no goal restores built-in priorities. A rejected update leaves the last valid focus in place until expiry.
- **Effect.** A valid focus asks the relevant producer to evaluate that target even if the old nearest-target picker would omit it. Prioritize a feasible matching task within its discretionary tier. For example, prefer a high-priority capture over an ordinary raid using the same free armies. Suppress conflicting destructive tasks on a protected capture target. Preserve emergency defense, legality, supply, minimum readiness and active commitments. Apply changes to free capacity at the next planning boundary. An active mission changes only at an explicit safe transition.
- **Feedback.** Acknowledge receipt separately from execution. Return revision, status, reason, mission ID when allocated, time and next review. Typical sequence: `accepted → blocked(authority) → active → done(owned)`. Distinguish invalid inputs, supersession, expiry and failure. Expiry removes the preference. It never issues a cancellation by itself.
- **Transport proposal, unverified.** First test a manual local writer and a read-only game hook. Publish a small versioned file by atomic same-directory replacement under ignored `work/`. Poll once globally at a bounded game-time cadence, never per army. Check size before reading and limit parse work. The build index contains file access functions. Prove path resolution, safe parsing, pause/load handling and worst-case latency on both boots before enabling writes to goal state. Use the existing log for bounded snapshots and acknowledgments. If file polling stalls play, keep the same contract and test an explicit local console input path. No inference, network calls or waiting for responses in the game loop.
- **Failure mode.** The default director always runs. No provider means normal autonomous play. Generate a fresh session token on load. Discard delayed responses for old matches or snapshots. Keep the provider optional and off by default. A provider reads the approved snapshot and emits data only. Replay recorded accepted updates at their game times for debugging. No external service is needed to test steering.

## Delivery sequence

Each numbered item is independently reviewable. Keep behavioral changes separate from mechanical file moves. Ship the first two repairs before introducing new movement policy.

1. **Fix recovery.** In `build_worm_release`, require exactly Regroup. Verify current membership, phase, step validity and a usable walk destination. Preserve the vanilla Engage path. Add controls for no path, phase transitions and an order replaced during evasion. Gate: no Engage release Move, exactly one valid Regroup resume, no new stalled Regroup.
2. **Fix commitment renewal.** In `bkcamp/muster.py`, renew only existing eligible capture members before the fighting skip. Do not recruit unrelated fighters. Honor claim refusal before stamping membership, counting strength or sending commands. Extend the existing test to check `tkp/tkt`, multiple passes beyond TTL, refusal and release on capture end. Gate: both Lardah tests pass on both boots and a targeted match shows no competing Pillage by the same members.
3. **Measure and isolate sends.** Extract generic command helpers from `worm.py` into `rules/commands.py`, migrate imports and `behave.py` wiring, preserve rule identities. Require byte-identical output for the move. Separately add source, owner, phase, requested versus snapped point, result and observed progress to diagnostics. Include the raw escape Move. Verify the actual engine result type before interpreting success. Add a build-time inventory of direct AI mutation sites and their migration status.
4. **Give one mission real ownership.** Extend `tasks.py` and reconcile a campaign capture plus its associated vanilla orders first. Shadow-log disagreements with priority-only decisions. Make the campaign the parent and a compatible order its executor. Test same-priority collisions, denied steals, order replacement, death, save/load and player takeover. Enforce for this slice only when every known writer to its armies is covered.
5. **Replace worm cancellation for the covered slice.** Implement the interruption lifecycle and movement authorization first, retaining current destination choices for comparison. Gate march, gather, strike and competing micro at their existing hooks. Trace the existing hold predicate on release to explain rapid reopenings. Gate: no stale sends, no claim loss, no redundant command while moving successfully, no indefinite wait. Keep legacy behavior for uncovered orders.
6. **Enable coordinated escape.** Add a bounded candidate evaluator, first in shadow, then compare to step 5 in actual matches. Start with nearby rock and divergent paths. Add proactive spacing only if traces show late warnings leave insufficient time. Expand one order class at a time. Remove duplicate `wfled/wrel/wdest` control paths after the final consumer migrates. Keep event compatibility for reports.
   The shadow evaluator is in source behind `WORM_ESC_SHADOW` (`worm._esc_shadow`). After each flee Move it scores the land points of the flee's first ring with land and of the next ring, at most 32, with the flee's own point. The score adds distance from the worm (capped at 60) and progress toward the army's destination. It subtracts the walk and 40 for each point within 25 of one already chosen this pass for the same order. The flee still decides. Each moved army logs `wesc` at most every 3 s: `f`, `a`, `oid`, the flee's point and score (`cx`, `cy`, `cs`), the best point and score (`bx`, `by`, `bs`), the land candidate count `n`, and `diff` when the two points lie more than 20 apart. Probes pass on both boots. No live match has logged `wesc` yet.
7. **Finish the command migration.** Cover defense and resupply, hunt and rally, raid and siege, then direct raze, extraction and supply actions. Test the existing [command conflicts](INPUT-SPAM-TODO.md) by source. Remove redundant suppression only after equivalent coverage. Keep genuine post-retreat cooldowns and share limits.
8. **Make launches comparable.** Extend the shadow board with candidate sets and actual overlap. Compare current and proposed choices in the same pass. Start enforcement with raids and sieges, then hunts and discretionary defense. Avoid activating the current proximity-only gate as an allocator. Keep main-base emergencies outside discretionary ranking. Gate: no double booking, no partial launches from failed bundles, no starvation from stale proposals.
9. **Connect goals.** Add built-in goals plus a scripted in-memory provider. Start with a capture versus raid conflict, then add defense, pressure and recovery. Implement the file transport behind a switch. Test a live set, replace and clear while the same match runs. Plug an LLM into the tested adapter last. Gate: the same accepted input and snapshot produce the same local decision regardless of provider.
10. **Tune from outcomes.** Only after command stability, revisit campaign damage, fog-driven defense swings and logistics. Use time dealing damage, army value lost per HP removed, predicted versus actual arrival and supply exhaustion to isolate the limiting factor. Delete superseded exceptions and update policy, architecture and progress together with each promotion.

## Verification and release

- **Offline.** Extend [the emitted-code probes](../tools/campaign_probe.py) alongside small geometry tests. Use the two recorded clusters as stationary exposure fixtures. Add a six-army mission with two exposed, a safe current path, no rock, snapped points colliding, an unmarked bystander, an outside bite center, two worms, an isolated hero, a last occupier, a moving retreat and a denied Move. Shuffle input enumeration and require stable choices. Test a phase change between decision and send. Assert no action after loss of ownership.
- **Live.** Run `lardah` seed 5705907 for the regression and `raze` for broader campaign effects. Use the [testbed workflow](../README.md) through Steam. Trigger missing cases deliberately. Match seeds reproduce geography only. Compare the same scenario, faction, speed, build, logging and game-time windows across baseline and candidate. Keep a no-warning control. Never count incremental archives of a single run as separate matches.
- **Measure episodes.** Add a worm/attack ID, faction, exposed IDs, projected and observed positions, phase, chosen action, rejection reason and release cause. Count a continuous warning once through its clear transition. Report episodes, attacks, deaths per attack, fraction with 2+ losses, value lost per exposed army, hero losses, time to rejoin, interrupted mission completion, backward travel and command reversals per army-minute. Keep command attempts separate from effects. Old same-time clusters are a proxy only.
- **Promotion.** Hard failures include any stale-generation command, unauthorized takeover, accidental order cancellation, unresolved hold past review, invalid log, engine exception or failing probe. For a first comparison target at least 30 exposed group episodes per variant over multiple seeds and report denominators by scenario. Require fewer multi-loss episodes and lower value lost without poorer capture completion, defense or sustained base damage. Sparse attacks or conflicting outcomes mean more targeted runs. Shadow choices alone cannot demonstrate survival.
- **Cost.** Preserve 1 s warning, 2 s reconciliation and 10 s strategic passes. No new per-frame world scans. Skip geometry when no threat exists. Start with up to eight candidate directions and a fixed number of time samples. With A armies, K bounded options and H fixed samples, update per-center exposure incrementally in O(K × H × A²) worst case. Cap board candidates and forecast calls, cache only within a consistent pass, invalidate on dispatch. Profile pass duration, query counts, memory and log volume. Use a provisional 5% maximum regression in median game-time throughput with matched logging. Investigate spikes separately.
- **Rollback.** Keep independent switches for owner enforcement, interruption handling, coordinated escape, board kinds and external goals. Disable dependent features together at a clean mission or match boundary. Never run two movement executors for the same army. Preserve the two narrow fixes when rolling back experimental features.

Run the regression checks from the repository root. The two original tests failed on both boot variants at the baseline. The expanded probes exercise emitted branches, shared claim renewal, conflicting orders and move results. A live match is still needed to establish arrival and survival.

```powershell
foreach ($boot in 'hlboot.dat', 'hlbootdx.dat') {
    $env:AIMOD_TEST_BOOT = $boot
    .\.venv\Scripts\python.exe -m unittest discover -s tools -p 'test_lardah_capture.py'
}
Remove-Item Env:AIMOD_TEST_BOOT
```

For each change also run the [full checks](../README.md), patch and re-parse both boots, verify strict log health and inspect the intended behavior. Require byte identity only on pure refactors. Keep trap-handler logging off.
