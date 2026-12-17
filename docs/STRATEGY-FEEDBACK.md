# How to tell whether the AI is playing to win

Implementation plan | 17 December 2026 | Proposed work, no runtime changes

Give the patching agent one short match review, a history of recurring decisions and a way to test one explanation. For each of the four players ask **what was its best credible path to first place, what did it spend to pursue or protect it, and who actually benefited?** Include the winner. A player can make an excellent decision and lose. A winning player can repeatedly get away with a mistake.

Start offline. The useful part of reinforcement learning here is keeping a decision, the information available at the time, the alternatives, and the delayed result together. The game supplies the final reward. An LLM can propose explanations and experiments. It should never assign itself points for following its preferred strategy.

**Start with the next decisive event in each player's game.** A vote in 40 seconds, a tax due tomorrow, an assassin already at work and a rival one purchase from victory can all matter more than the largest army. Work backwards to the earliest decision that could still affect the event. Then follow the cost forward to see whose winning chance the intervention protected. [Mechanics review and implementation cases](STRATEGY-EVIDENCE.md) gives the precise joins, missing observations and experiments.

## What the archives already tell us

The first 17 December scan found 243 logs without the literal `win` row and four with a **blocked** Atreides Hegemony victory. A fifth such crossing appeared in the next archive, 125641. There were no observed unblocked wins in those 248 files. Older logs can still explain execution. They cannot establish a win rate. The two campaign examples below verified against their metadata and parsed as one session each without dropped rows. Both used `KILL_DAYS_DIV=200`, a forced campaign exercise.

**Example of the review the agent should receive**

> **120610 · Coalition formed, intervention stalled before assembly.** Around game second 850 the three challengers made peace with one another. Each reported an intervention against Atreides. All 126 campaign state observations across the three were phase 0, with Arrakeen at 100% life. Atreides went from 20,900 Hegemony at g860 to 29,600 at g3560 and crossed the blocked threshold at g3615. Ten Liberate orders ending against Atreides villages were cancelled. There was activity elsewhere. The 372 raid rows over the entire file include 30 starts. Counting every row as a refusal would misdiagnose the game.
>
> **122247 · Assembly alone did not settle the race.** All three challengers now show phase 3 samples. The lowest observed Arrakeen life in campaign state rows was 87%. At g3370 Atreides spent 100 Influence to force peace on Smugglers. Their Liberate order 51570 was cancelled in that tick. A new war attempt hit PeaceGracePeriod. Atreides crossed the blocked threshold 28 game seconds later. Do not patch Smugglers' acceptance logic on this evidence. Seven retreat traps also compromise this run.
>
> **Next investigation.** At the first intervention review, could each participant actually arrive, inflict enough lasting damage, and still have a route to win? Compare forecast assembly and damage with observed times, own progress and the other two players' contributions. Look for an equivalent case that succeeded. If no timely alternative was available, inspect earlier spending or the forecast. These two runs establish neither the effect of a patch nor the value of attacking more often.

Audit trail in local `work/logs/`, using original one-based lines. Game time `g` is in seconds.

- `20261217-120610-8bea01e4-d6bfcdf1b9.log` — state 22050, 22199, 22226, peace 22249–22275, plans and Hegemony 22412–22437, last Hegemony before cutoff 84116, threshold 85458. There were 325 raid refusals before the threshold and two more after it.
- `20261217-122247-a309531b-f8639de55e.log` — traps 53652–61248, life 60485, Fremen phase 3 at 66746 and 70207, peace and order 87769–87780, blocked declaration 87807, threshold 88599.

## Build in this order

### 1. Establish which matches can answer which questions

Built: [matchoutcome](../tools/matchoutcome.py) classifies each session from its `win` row as win (reward 1/0), blocked milestone (no reward, review cut at the row) or censored (timeout, missing hook, truncated, unknown winner or stop), flags traps, rule failures, gaps, ambiguous controls, bad builds and partial sessions per revision (`tally`), dedupes archives by SHA-256 and keeps engine-enabled routes apart from planner routes (`vplan.en`). `testbed on` / `mod match` record a `launch` block that `mod log` binds to the archive only when boots and time match; old archives stay unknown. The stop line carries `blk0` / `blk1`. Left: starting positions, macro press times and fog in the launch record; steering history beyond the goals hash; the review must apply `ai_off_periods()`.

### 2. Reconstruct the four-player race from existing rows

Built: [strategyreview](../tools/strategyreview.py), one chronological pass over prepared rows with the latest observation per player and its age, forecasts (`el es elr kd rev kr sd`, `eta`, `fin`) kept apart from observations, decision and retrospective views, intent to effect for campaign phases, orders and forced peace, per-faction cost, and a `strategy` section in logfeedback (cached by content hash, never part of `--strict`). [strategypush](../tools/strategypush.py): per faction a push-to-victory line (own route, what it did against the leader, what rows show it spent; the leader's defence; the 20k-30k window) and a bad-action ledger (kinds in `LEDGER_KINDS`, each with time, cost or `unknown`, reason, rule and rows; joined to the standing `vdec` / `vplan` decision, absent `est` / `alt` named absent); the full ledger is in `mod log --details` / `--json`. `next:` names the binding obstacle of a campaign in go. Left: slack joins (below), pending events beyond Hegemony / CHOAM / Governor, assassination effects, Authority spend (only the `snap` stock is logged), failed operations beyond `wfail` (no cost in the rows).

- **Race.** Join `bthreat`, `vheg`, `choam`, `chbuy`, `cnest`, `cnr`, base life and eliminations. Show each player's route, limiting resource, next concrete milestone and change since last review. Include military and assassination threats where observed. Mark unsupported routes unknown. In [victory.py](../tools/rules/victory.py), `el/es` are padded comparison values, `elr` is a forecast deadline, `kd` an estimated kill duration and `rev` a review time. None is a measured outcome. Normalize days and seconds using build-specific timing.
- **Intent through effect.** Join `vplan` and `bkill` to pair decisions, orders, campaign phases, operations, ballots and spending, then to settlement, damage after recovery, changed ownership, actual votes and route progress. Link by faction, target, order or offer identity. Flag ambiguous links. A launch is not a result. Compare forecast times to realized milestones only where observable.
- **Cost.** Track losses, time committed, home exposure, tax shortfalls and deferred investment alongside the outcome. Include economic and political progress while armies fight. Show who advanced while the others paid.

Keep two views. The decision view contains only information available to that player then, including sightings with age, legal constraints and adviser restrictions. The retrospective view contains all four trajectories, hidden actions and the eventual outcome. Require explicit evidence for visibility. An omniscient replay cannot establish that an ambush was predictable.

For each pending event keep the beneficiary, affected players, prerequisites, earliest plausible effect, deadline, last useful start, current blocker, committed resources, evidence and next observation. Track plausible paths in parallel until their prerequisites fail. A Governor nomination, a buyable CHOAM majority and an estimated Hegemony finish have different certainty. Prefer actual countdowns and legal quotes to extrapolation. Keep survival threats distinct from routes that directly win.

At each major commitment link competing uses of the same **remaining** resource. Examples include Influence for war, a ballot or a peaceful annex, Solari for shares or a Cell Search, an agent for infiltration or defense, and the next research slot. Record remaining slack after hard payments and current reservations, taking care to subtract each once. Evaluate the best feasible alternative that would be crowded out, the cost of waiting and any cheaper response a partner can credibly supply. Mark a dependency unknown when the necessary stock, date or promise was never observed.

### 3. Count opportunities and turning points

Built in strategyreview: episodes per actor, objective, target and legal state, split on a change in feasibility; supported / blocked / unknown from raw checks (time and legality; affordability, travel and information stay unknown); the stall stage; one shared battle counted once; turning-point chains; the three questions below, one `Window` line per distinct window (actor, target, objective, verdict, stall stage). Left: effects at the next review (now measured at the cut or window end).

At the decision, record the chosen action or wait and any evidenced alternative. Check legality, affordability after reserves, travel and setup time, information, commitments and deadline. Label feasibility **supported, blocked or unknown**. A logged veto alone cannot prove the gate was correct. A missing candidate cannot prove there was no alternative. Replace the interpretation of [revcompare](../tools/revcompare.py) `miss_*` counts with raw checks, distinct windows, assessed windows, feasible windows and unresolved cases.

Measure effects at the next review, the relevant deadline or settlement, and match end. Mark partial follow-up. Attribute direct effects by ID. Label subsequent changes as associations. For a stalled plan, locate the earliest supported break among recognition, choice, funding, mobilization, execution, conversion and reassessment. If the last possible response was already too late, walk back to the last decision that could have changed readiness.

Start with three questions, each with a way to disprove the concern.

1. **Can the plan finish?** Compare estimated time with first commitment, arrival, sustained effect and deadline. Repeated intervention without assembly merits review. Deliberate pressure that buys a winning council vote can justify it.
2. **Did the player convert an advantage?** Follow a lead or a resource windfall through the next feasible finishing window. Check denied wins, obligations, concealed threats and competing routes before calling delay wasteful.
3. **Who profited from intervention?** Compare all four route changes and costs. If A and B suppress C while D advances, inspect whether A bought its own chance, had a cheaper option, or faced an immediate loss otherwise. D's later win alone is insufficient evidence of a mistake.

### 4. Explain diplomacy, surprise and changing incentives

Built: [strategypairs](../tools/strategypairs.py) (`pair_histories`, `format_pairs`): six pair histories with both perspectives, offers joined on sender, recipient and `ot` in any row order, every status change classified as forced peace, voluntary deal, council effect, explicit declaration or unattributed, with who paid, who is barred until when (PeaceGracePeriod / WarGracePeriod, inferred from `Diplomacy_DiplomaticStatusChange_GracePeriod_Days`, stamps not decompiled) and the other two players' response. The assessments below carry observed values with their age and keep belief unknown. Left: partner forecasts recorded before the event, promised versus delivered support, trade beneficiaries (needs a ledger), reversal sequences, human matches apart.

**Treat support as specific to a decision.** “B will vote against A this council” and “B will protect our flank while we attack A” are different predictions. Even two players who both want A to lose may prefer different winners. For each pivotal actor keep three separate assessments.

1. **Can they still win?** List credible direct finishes, contingent recoveries if the leaders collide, and what the actor could see. Keep “behind”, “no observed route before the current deadline”, “believes they cannot win” and “eliminated” distinct. Only explicit evidence establishes a player's belief.
2. **Whose outcome might they prefer?** Track observed help and harm by recipient, prior costly betrayals, reciprocity, coercion, opportunity to recover, repeated support against one rival and explicit roleplay instructions. Keep competing explanations alive. A player can prefer C over A, punish B, sell support, switch sides or bluff. Give observation times and counterevidence. A trade alone establishes no lasting allegiance.
3. **What can they swing now?** Measure the votes, share supply, attack timing, information, resources or truce they control. Estimate what changes if they abstain, help as expected, support the other side or attack the exposed partner. Repeat after a lead change, a broken deal or the loss of their own route.

Assess two decisions independently. Did the trailing player preserve a plausible comeback or act consistently with a declared secondary goal? Did the contender expose its own finish to help it had little reason to expect? A spiteful move can be a foreseeable risk for the contender even if the actor's motive remains unknown. Preserve the autonomous AI's first-place reward. Record roleplay compliance separately. Never silently reward the AI for giving up or handing a chosen rival the game.

**Example.** D has fallen behind after A broke a pact. B pays D to oppose A. D backs C, whose election also blocks A, then lets B's army absorb retaliation. Report whether D fulfilled the actual terms, whether B needed a vote for a specific candidate, what B could verify before paying and whether C can now finish uncontested. If D promised only to oppose A, calling this a broken promise would teach the wrong lesson.

- For trades, ask what scarce resource each side acquired and which purchase, operation, defense or vote it enabled before the deadline. Show the recipient's gains and the other two beneficiaries. An even exchange can finance a rival's finish.
- For coalitions, separate a pact from an explicit commitment, joint action and coincident interests. Compare promised or expected support with reachable forces and actual arrivals. A partner defending home may be unable to help. Reassess after the common threat changes.
- For betrayal or deception, record the prior signal, what the observer believed, exposure accepted, visible warning, reversal, surprise cost and recovery. Without evidence of intent, describe the sequence as a reversal. Never infer a lie from a later attack. Track whether a player exploits misplaced trust as well as whether it is exploited.
- Review the fourth player's response after every major deal. Include successful pivots, defensible restraint and apparently successful bluffs as comparison cases. Keep human matches separate. Self-play alone cannot establish how people interpret signals.

Report partner forecasts only when recorded before the event. Separate support that was impossible, compelled, explicitly declined, partially delivered, redirected, or still unobservable. For repeated comparable forecasts compare expected and observed support by action and incentive. Include how often the AI could still recover after support failed, how much it spent to secure support and what it lost by distrusting a reliable partner. Never use a single permanent loyalty rating.


### 5. Instrument only the decisions the replay cannot explain

First measure which recurring questions lack evidence. Add a sparse decision row at the owning rule on a material change or review. Prioritize ballot choice (built: `cnact` `ch` / `sk` / `pl` / `fl` for rule ballots), actual research completion (built: `rdev`), contract settlement and assassination outcomes (built: `opatk` / `opinv` / `opsurv` per attacker). Built (see LOG-CONTRACT "Decision record rows"): `vdec` at each new victory response or target (stable `did`, chosen, `alt`, `iv`, `bind`, `est`, deadline `elr`), `did` on `vplan` / `bkill`, `vd` on `pdec` / `cnact` vote / `chbuy`. Left: `did` on orders, `bcamp`, raids and trades (other owners), a recorded wait alternative and expected contributor and arrival (the policy has none), pair and CHOAM expected effect / deadline. Link downstream commitments by a stable decision ID independent of `vplan.rev`. Capture existing inputs and calculations only.

- Record actor, target, objective, trigger, chosen option, best considered alternative including waiting, why rejected, binding constraint, expected effect and deadline. Distinguish never evaluated from evaluated and rejected.
- For joint plans record required support, expected contributor and arrival, evidence for that expectation, fallback and what would invalidate the plan. If the policy makes no such estimate, leave it null. That absence is a useful finding.
- Emit changes and a bounded heartbeat. Never rerun a decision, consume randomness or scan the map just to log. Follow the schema and compare bytes per game minute, runtime cost, memory and simulation speed on equivalent runs.

### 6. Give the patching automation a short, persistent memory

Built: the versioned `strategy` section and short review in [logfeedback](../tools/logfeedback.py), cached under `work/reports/strategy/` by content hash, session and analyzer version; aggregation in [strategyagg](../tools/strategyagg.py) (`summarize_cache`, `python tools/strategyagg.py --by faction route`: per scenario, build, opposition, faction, seat, phase and route the matches affected by each bad-action kind over eligible matches, seeds, push numbers; sorted by key, never ranked); the experiment history in [strategyexp](../tools/strategyexp.py) (`validation/experiments.jsonl`: facts with cites, proposed explanation and tested results kept apart, an unresolved owner is not repeated).  Per group it also gives feasible / assessed / unknown windows and counterexamples (matches without the pattern, matches that acted against the leader).

Give the agent one result and coverage line, four faction lines, up to three turning points, one successful comparison and one next experiment. Link to full evidence. Aggregate by comparable scenario, build, opposition, faction, seat, phase and route. Show affected matches / eligible matches, independent seeds, feasible windows / assessed windows, unknowns, costs and counterexamples. Prioritize recurring consequential failures with strong evidence. Keep rare decisive events visible. Never rank by log volume.

Choose the turning points across the entire match. A trade, lost ballot, forced truce and cancelled attack can be one chain. Report it once. Keep a separate coverage list of unobserved, unsupported and genuinely absent mechanics so a quiet espionage log never reads as successful defense.

Example of one proposed episode record, with source lines scoped to its parent report. A compact record lets the agent retrieve just the relevant raw events.

```json
{
  "session": 1,
  "game_s": 3370.08,
  "actor": "Atreides",
  "affected": "Smugglers",
  "action": "ForcePeace",
  "cost": {"Influence": 100},
  "observed": ["War to Peace", "Liberate order 51570 cancelled", "war blocked by PeaceGracePeriod"],
  "evidence_lines": [87769, 87772, 87777, 87778, 87780, 87807],
  "alternative": null,
  "hypothesis": "The leader protected a threatened village during its final race.",
  "unknown": ["Would the siege have succeeded?", "Would losing the village have delayed the finish?"],
  "terminal_reward": null,
  "eligible_for_strength_comparison": false,
  "exclusions": ["blocked victory", "forced campaign scenario", "retreat traps"]
}
```

Proposed instruction for each automation cycle

> Read the current review and prior experiments before editing. Pick one recurring, consequential decision or one verified defect. Cite the earliest evidence, what the actor knew, one plausible alternative and the strongest reason the original choice may have been right. Check the current owner and intervening commits. If evidence is insufficient, request a targeted observation or run. Otherwise state a falsifiable prediction and a cost to watch. After evaluation record the revision, matched runs, result, regressions and keep, revert or inconclusive verdict. Do not repeat an unresolved patch under a new description.


### 7. Test improvements against opponents that stay comparable

Built: [bench-enabled](../testbed/scenarios/bench-enabled.json) (`allowVictories` all three), `bench.py --tier enabled`, the `--focal` arm (one mod seat in the human slot, three vanilla), `--game-min`, a per-run `outcome` and launch check, and a verified `win` in benchmetrics. [pilotcheck](../tools/pilotcheck.py) (`python tools/pilotcheck.py <archive>`, and a block in the strategy review) reads one archive's effective boots, controls, start resources (after the storage cap) and victory handling against the launch record, each `ok` / `mismatch` / `unknown`. Left, live only: one `bench.py --tier enabled` seed, then `pilotcheck` on its archive; it needs a real match because the effective boots and stock exist only in a played run.

**All four seats running the same revision always average 25% wins in completed games with one winner.** Use those games to study interaction, faction balance, exploitation and route diversity. They cannot measure a global gain in strength.

1. Pilot identical matrices at the baseline and candidate revisions. Rotate the four factions and repeat seeds because identical maps can play differently. Use the existing mixed arm to measure how often its fixed vanilla seat wins against the three mod seats. This is a group comparison. Vanilla shares the data pack, so freeze it and shared fixes.
2. For individual strength use the `--focal` arm. Report the Medium difficulty limitation separately. Validate controls before expanding to other seats. Do not claim a head-to-head against an old build.

Only after enough clean finishes, try an offline model estimating each player's chance to win from information available at a review. Compare with simple faction/seat and current-race baselines on held-out matches, seeds and revisions. Check probability calibration and prediction error. Use surprising changes to find cases to read. A predicted swing cannot price an unchosen action. Validate alternatives through matched policy experiments. Keep the model outside the game.

## First change to ship

1. Outcome classification is built. Ship the four-player timeline and run the enabled-victory pilot. Start collecting comparable results immediately.
2. Build three offline reviews in parallel on that timeline. Follow Influence from trade through council to war, follow tax and market deadlines through spending, and follow campaign requests through research to usable military power. Include the two campaign examples above. Publish the short review from step 6.
3. Add sparse evidence for unresolved links (built: coalition ballot alignment `cnact`, assassination start / detection / termination). Exercise offense and defense together (`assassim`). Use [the coverage cases](STRATEGY-EVIDENCE.md) to decide what needs a focused run.
4. Compare hypotheses on held-out games. Keep a separate result for each opposing lineup. If a change only exploits one predictable set of partners, record that limitation.

First experiment, done (victory.py): 120610's `kd=2` / `mode=run` came from the killplan's KILL_DAYS_DIV 200. Under normal settings a fresh intervene needs `elr` above about 672 days, so a 150-day leader gets `disrupt`. The real hole was that `run` dropped assembly days while every campaign stayed in phase 0; a held intervene now reads `mode=asm` and counts assembly until the campaign leaves attrition. The competing explanation held: bkreach gave Pm/Da mean 0.27 against the muster bar 1.65 (gate share 0.68). The `sd=99` CHOAM flag is `CH_NONE` (no finish), not a forecast. Left: feed campaign reach into the planner (needs a reach map posted by bkcamp) and measure timely effects live.

Offline tests cover session isolation, stale observations, duplicate checks, forced versus voluntary effects, missing data, cutoff and attribution. Supply choices as fixture inputs. Never assert a preferred partner, attack, route, timing, win rate or scoring formula. Judge strategy in matches under [AI policy](AI-POLICY.md) and [the testbed procedure](TESTBED.md).
