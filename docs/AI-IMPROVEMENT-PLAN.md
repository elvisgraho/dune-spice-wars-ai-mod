# Making the AI stronger and cheaper to run

Implementation proposal, 19 December 2026. Reviewed at [a04df75](https://github.com/elvisgraho/dune-spice-wars-ai-mod/tree/a04df75)
on game build 26892463. [AI-POLICY](AI-POLICY.md) describes shipped behavior. This document proposes changes.

**Start by validating match settings and linking forecasts to orders. Then fix blocked captures and unfinished CHOAM purchases
in separate revisions.** Preserve autonomous play, the existing victory director, task claims, command
wrappers and diplomacy owner. The most valuable new behavior is deciding when a diversion is worth
breaking a commitment. Build that decision at the point where two missions actually compete.

### Implementation status (19 December 2026)

- **Built §1 (`a1c6567`, `06db548`, `e760c30`):** frozen setup/effective diff, runtime binding (`game_build` in `logarchive`/`mod`), attempt history & pre-horizon quarantine, `bench.py compare`, `benchmetrics.compare_by_seed`, fixed `pilotcheck.py`.
- **Built §2 (`e4590e7`, `25c9a54`; verified live in `20261219-104702`):** order-linked siege forecasts (`aid` through `siege.py` → `join.py` → `inject.py` → `sdiag.py`, `sfca`, `sdmg`, `sfire` `oid`/`aid`/`cid`, zero false links).
- **Built §3a (`383a35b`, `bd84548`; verified live in `20261219-104702`):** `rules/annex/eligibility.py` wired into `pannex_fallback`, `pannex`, `pannexreach`, `hegfinish` (`BlockedBy(RenegadeControl)` 106 → 0).
- **Built §3b + CHOAM strategy (`59352b1`, `fe8957b`; unrun live):** strict `bonus_min = floor(total × num / den) + 1` predicate + engine-derived `chstake.run_cost`, Minor Houses supply in `chfin`/line-2, public 10-day EMA `chne`, active-only rival horizon, and level-gated `war` reserve.
- **Built §4 (`77cc2b6`, `e7f89ba`, `410bbfc`, `12c54a3`; live match running):** public vs private separation (`hegfinish`, `siege.emit_fc_ratio`, `capcontest`, `choam.chfin`, `steer/digest.py`) + `cost.py` scan/timing instrumentation. Broad caching / `heal/destinations.py` profiling remain open pending live `cost` scan measurements.
- **Built §5 (`345a541`, `7160f49`, `46eba9a`, `bd2e2e3`; live match running):** `strategypush.py`/`ownership_report.py` order attribution (verified on Odnun 41342/55306/68572) + `rules/heal/defdiv.py` diversion check in `_defense_extras`.
- **Built §6 coalition (`c330762`, `8f69c44`; unrun live):** `vstrike.py` credit revalidation, separated `VS_FREE`/`VS_GATH`/`VS_SENT`/`VS_ARR`, `VS_OFFER` arrival-window selection, and `muster.py` bounded waiting (`vsrel`, `VS_SKIP`). §6 debt deferred pending live checks (carry model `(218)` already reduced `soldis` 38 → 17 → 12).

### Implementation order

- **First review.** Reproduce the benchmark mismatch offline (§1) and capture the unchanged baseline.
  Split cross-revision reporting from the smaller run-validation fix. Add order attribution (§2)
  before using forecast errors to tune combat.
- **Next two patches.** Check capture eligibility (§3a) and market completion (§3b) separately.
  Both have narrow engine contracts and can be verified without a full competitive tournament.
- **Then improve decisions.** Separate private information before caching forecasts (§4). Use the
  corrected order history to pilot village defense reassignment (§5). Extend only the parts that
  demonstrably help to coalition or debt decisions (§6). Apply the structural rules in §7 throughout.

## What the evidence supports

The nine archived `normal` launches on 18 December share seed 5705907, faction order, Normal difficulty
and scenario hash prefix `28a9413`. Two crashed on 85283c0. Atreides won all seven completed games by
Hegemony. In the last three, Fremen was first observed above 20,000 Hegemony, 120–190 game seconds
before Atreides. Investigate how a lead turns into a finish and which interventions still work against
either contender. A faction-specific penalty would fit one map and obscure that question.

These are different revisions. The latest match predates changes 214–218. The archive reports a dirty
working tree. Its two installed boot hashes match the launch, but the revision alone cannot reproduce it.
Run the current revision unchanged first. Keep the existing [open checks](../progress.md), including
the [combat push](COMBAT-PUSH.md) checks, separate from experiments below.

Evidence references below use game seconds (`g`) and original log lines in session 1 of
`20261218-182515-73d9e4d5-7a2480f67d.log` under local `work/logs/`.
SHA-256 `7a2480f67da6a268050c532a868aae8730e6ae89676d957bbea5d5ca92aa58a3`.
The archive is local. Reproduce the review with [matchoutcome.py](../tools/matchoutcome.py),
[pilotcheck.py](../tools/pilotcheck.py) and [strategyreview.py](../tools/strategyreview.py).

## 1. Make comparisons trustworthy

**First change, offline only.** Fix [bench.py](../tools/bench.py) before comparing strengths.
I passed the bound launch above to `launch_diff` with `resolve` for `enabled`, base, rotation 0,
seed 5705907. It returned an empty difference list. The archive says Normal. The template omits
`aiDifficulty`, which [mod.py](../tools/mod.py) defaults to Insane. Also, `finish` marks mismatched runs
done, and `collect` includes them and lets them determine the comparison horizon.

1. In `prep`, freeze the resolved scenario and expected run identity. Use the existing saved scenario,
   [derive_setup](../tools/logarchive.py) and a normalized difficulty field. Compare effective settings
   including seed, order, slot, controllers, difficulty, fog, map size, starting overrides, grants,
   macros, speed, victory rules, switches and time cap. Ignore descriptive text. Never reconstruct
   yesterday's expectations from today's template. Bind the actual game build, revision, dirty state,
   pack and both boot hashes. Check hashes against the intended build for each run. Candidate and
   baseline boots will differ.
2. Keep every attempt. Separate a finished run from a comparable one. Report missing binding, mismatches,
   duplicates by content hash, missing setup, unexpected steering, damaged sessions and failed starts.
   Quarantine incompatible comparisons **before** choosing the horizon. Count crashes and timeouts per
   revision even when excluded from paired wins. An unresolved game has no winner. Never replace a
   failed attempt silently on retry.
3. Correct [pilotcheck.py](../tools/pilotcheck.py). `set_isAI` also runs during construction and on
   vanilla-controlled seats. Its presence does not identify the controller. Derive mod vs vanilla from
   installed switches plus [vgate.py](../tools/rules/vgate.py), use activation transitions to verify
   AI control, and flag conflicting execution evidence. Empty resource overrides mean the engine supplies
   the start. Report the first observed stocks separately. The current reader reports them unknown.
4. Add a comparison of two saved matrices. Pair by scenario, seed, rotation, arm, focal faction and
   repetition. Keep whole matches together. Show paired wins, losses, unchanged outcomes, missing pairs
   and censoring by faction and seed. Report short-horizon behavior separately from final outcomes.
   [benchmetrics.py](../tools/benchmetrics.py) currently treats faction differences as independent in
   its bootstrap and sign flips. Aggregate within seed before estimating uncertainty across maps.
   With four maps show the four differences and call the result exploratory.

**Proof.** Replay the Normal/Insane mismatch above. A duplicate renamed log, swapped seats, unexpected
grant or unbound run cannot enter a pair or shorten its horizon. A clean timeout stays in the attempt
count with a null reward. Check these as reader contracts in small synthetic fixtures.

### Match design

- **Reproduction.** Run `normal` once without goals or a sidecar. Check health, the outstanding five
  changes, and whether the relevant opportunity occurred. Use `killplan` for forced campaign mechanics,
  `closerace` for leader changes, `choamlead` for market behavior and `diplocase` for diplomacy.
  Keep their results separate from ordinary wins.
- **Pilot.** Rotate four seats on one seed with enabled victories. Play the base and focal arms on
  both revisions. Check the first archive of each arm before continuing. Base measures interactions.
  The focal arm measures one mod seat against three vanilla opponents on the shared pack and shared
  crash fixes. The slot reads Medium after `ai true`. Keep that handicap identical across revisions.
- **Screen.** Extend to the four seeds below, reusing verified pilot runs. That is 16 focal and 16
  all-mod games per revision if both arms run. With a limited budget prioritize the focal pairs.
  Repeat uncertain cases and reserve additional unseen maps for confirmation. Alternate revision order
  across matched blocks. Freeze the pack, shared fixes, game settings and steering state.
- **Interpretation.** Four identical controllers in a completed single-winner game always average 25%
  wins. Use self-play to examine lead conversion, diplomacy, route diversity and weaknesses by faction.
  Confirm improvements against other lineups, including a mixed arm and human play when available.
  A win gain against one vanilla lineup is evidence specific to that lineup.

The following existing commands create and preview a matrix from the repo root. They launch no games.
Use a unique name per revision. The proposed cross-matrix comparison above is still to be built.

```powershell
.\.venv\Scripts\python.exe tools\bench.py new reviewA --tier enabled --focal --interleave --seeds 5705907,2718281,3141592,1618033 --game-min 150
.\.venv\Scripts\python.exe tools\bench.py plan reviewA --limit 2
```

Interleaving puts one base and one focal run first. The runner estimates 1.2 hours for this initial
pair, 4.9 hours for one seed across all rotations and 19.5 hours for all 32 games per revision.
Victories may end games early. Stop after the first pair if launch identity or controller evidence
fails. Use focused games for individual patches and reserve the full comparison for a release candidate.
The preview prints commands relative to the parent game directory.

`--game-min` sets a real-time allowance via an estimated speed. Check actual game time and censoring.
Use [TESTBED](TESTBED.md) for running the pilot. The enabled template permits Hegemony, Political
and Economy alongside Supremacy. Match its effective difficulty across both arms.

## 2. Link forecasts to the order that actually launched

**Second change, diagnostics only.** At O-waz the Fremen gate evaluated 622,497 vs 410,153 at g5789.69
(L98280). Order 75457 followed with 14 armies from a pool of 19 (L98295). At g5907 the `sact` fields
described as the launch forecast read 275,340 vs 1,079,293 (L101857). The order was cancelled at g5912.
This discrepancy alone cannot tell us whether enemy reinforcements, a different selected force or
an unrelated estimate explains the failure.

[forecast.py](../tools/rules/forecast.py) saves the first positive attack evaluation per **place**
for 120 seconds. A hypothetical capture scan can write it. [sdiag.py](../tools/rules/sdiag.py)
reads the place without checking age, faction or order and throttles by target.

1. Leave the synchronous `fco`, `fco_t`, `fct` and `fct_raw` readers intact. Remove persistent launch
   recording from the generic query. Assign an attempt ID at the actual gate in
   [siege.py](../tools/rules/siege.py). Record the pool, forecast window, sides and partner adjustment
   as observed there. Emit the ID even when detailed candidate logs are throttled.
2. Carry the attempt through selection in [join.py](../tools/rules/join.py). At a successful
   `AIOrders.addOrder` return, bind it to the returned order using the existing
   [order observer](../tools/inject.py). Check actor, target and action. Clear pending state on
   refusal, trap and return. A nested call must not inherit the outer attempt. Leave an ambiguous
   or unrelated order unlinked. Never infer acceptance from the closest timestamp.
3. Read the stored record by order at first Action. Include `oid`, time, selected membership,
   arriving power and missing members. Distinguish Action from first damage. Clear on stop and
   [sweep](../tools/rules/sweep.py). Use a campaign ID for direct assaults with no order.
   Update [logschema.py](../tools/logschema.py), [log contract](LOG-CONTRACT.md) and readers together.
   Label historic place-only figures as unverified. Keep an absent forecast distinct from zero.

**Proof.** Two factions evaluate the same village, one is rejected, the other marches longer than
120 seconds, then a later order reuses the village. Each accepted order keeps only its own record.
Report linked and unlinked counts. Re-evaluate the O-waz hypothesis before changing combat ratios.

## 3. Fix two decisions with clear engine rules

These are independent small patches. Each can proceed once the unchanged baseline is captured.

### 3a. Check the capture method before scoring a village

I counted **826** `pannex` refusals with the exact result `BlockedBy([ETrait(RenegadeControl)])`
across the last five completed normal games. In chronological order the counts were 170, 157, 156,
171 and 172. In the last game they were concentrated at Aynha (67), Dalval (57) and Sadram (48).
These are repeated attempts against three villages, not 172 lost captures.

The effective CastleDB `trait` rows give a more precise rule than a blacklist. `RenegadeControl`
and `Devastated` both set `Untargetable` and block `PeacefullyAnnex`. The first requires clearing
the overseeing renegade base, the second can expire. `HostileVillage` blocks the ability but leaves
the military route open subject to its own checks.

- Add a small shared emitter in `rules/annex/eligibility.py` for known target and method restrictions.
  Return the blocking reason and, when observable, what must change. Use engine checks for the final
  action. Preserve other factions and unknown mod abilities. Keep the private budget policy in the
  owner path, including the `noreach` exception.
- Apply it before ranking in [pannex_fallback.py](../tools/rules/pannex_fallback.py), the vanilla
  [pannex gate](../tools/rules/pannex.py), [pannexreach.py](../tools/rules/annex/pannexreach.py)
  and both routes in [hegfinish.py](../tools/rules/hegfinish.py). Review `VH_FREE` and `_tail` too.
  A rejected village must not reappear as an extra capture in the extrapolated finish. Preserve
  executing captures. If only a prerequisite is possible, price its time and force separately or
  leave the capture out until the blocker changes. Continue to the next valid candidate.
- **Check** the blocked state, its removal, and hostile-but-attackable villages. Follow the published
  and own slots (`pu1..3`, `u1..3`) through `pstart` or occupation to ownership. Count recurring
  rejections per blocked target and missed legal captures. Do not reward silence from a disabled issuer.

### 3b. Finish a CHOAM bonus purchase

Atreides' last `chbuy` at g6395 took it to 160/1649 (9.70%). A five-share lot would have crossed
the first threshold if still affordable and available. [choam.py](../tools/rules/choam.py)
marks an ordinary shortfall smaller than a lot as reached. [chstake.py](../tools/rules/chstake.py)
also treats equality as holding the line.

I checked `logic.state.ChoamMarket.updateFactionBonuses` in the installed boot. The comparison is
**strict**. Equality sets the bonus stack to zero. See [engine notes](REVERSING.md#choam-market-logicstatechoammarket-f14239-14306-hlboot-ids).
For the pinned thresholds the minimum qualifying stake is `floor(total × threshold) + 1`.
Use integer arithmetic for the pinned fractions or verify the final ratio with the engine.
At 1,000 shares the minimum holdings are 101 and 301. At 1,649 the first is 165.

Use one completion predicate for bonus-mode target selection, path cost, purchase, maintenance
and `plan_stamp`. Recompute against the current denominator after settlement and dilution. Price
the actual quantity sent, respecting an available pool smaller than a lot. Keep cooldown, affordability,
war reserve and engine refusal checks. Treat a strategic 45% target, a blocking purchase, Corrino's
per-percent benefit and an economic victory as distinct motives. No forced spending.

**Check** equality, one share either side, changing totals and refused buys. In a live game inspect
`chbuy`, settled `chtx`, active bonus, missed taxes and foregone recruitment. The threshold is an
engine contract. Whether the stake is worth pursuing is a gameplay question.

## 4. Separate what the AI knows from what it can do

This is the prerequisite for broad forecast caching. The public Hegemony path skips private orders in
`_live_annex`, yet `_scan_captures(pub=True)` still scans the subject's armies, calls `_peace_ok`
with private council and war reserves, shares `VH_WEAK` with the own scan, and invokes
[emit_fc_ratio](../tools/rules/siege.py) which consults [internal claims](../tools/rules/fieldable.py).
The occupation branch reads siege state even without a viewer. The CHOAM estimate uses reserved
Solari before publishing `chfin`. [bkill.py](../tools/rules/bkill.py) publishes shared deadlines,
and [DigestBuilder](../tools/steer/digest.py) accepts `bthreat` before filtering by faction.

1. Keep globally shared facts small. Allow only verified common observations into shared `bthreat`,
   public capture slots and the shared leader. Preserve the existing owner forecast with private
   commitments for our own actions. Remove shared weak-candidate results between the two views.
   When a hidden input is missing, use an observable estimate or mark it unknown. Zero enemy
   resistance and infinite enemy resources are both misleading defaults.
2. Use `viewer.canSeeInformation(kind, subject)` for resource and intelligence permissions, and
   [intel.py](../tools/rules/intel.py) for detected armies and aged sightings. Verify the exact
   information key in the effective data. A visible army does not disclose its internal claim.
   Keep other factions' siege progress sight-gated. Preserve the project's separately documented
   observation of public Peaceful Annexations. See [visibility notes](REVERSING.md).
3. Audit the inputs to Hegemony, CHOAM and Governor separately, including tax affordability, production
   and planned reserves. Keep shared output conservative until an observer-specific refinement is
   needed. Add that refinement at [victory.py](../tools/rules/victory.py), keyed by viewer and subject,
   with the viewer's own goal and deadline. Migrate [capcontest.py](../tools/rules/capcontest.py),
   diplomacy and adviser consumers together if the meaning of a published field changes.
4. **Proof** with two otherwise identical observations. Alter only hidden orders, reserve maps and
   unseen troop positions. Public output and the uninformed viewer's digest must stay unchanged.
   Then reveal a force, remove sight and let the sighting expire. Check freshness and cleanup.
   Compare the same observation with steering absent and with a no-op adviser. A requested action
   must still pass local legality, ownership and budget checks.

### Where to optimize

I compared `cost` rows 2 through 111 inclusive in each completed archive below. Each row accumulates
about 60 game seconds. Values are **mean milliseconds per measured window**, across controllers.
Section times nest inside `tick`. These measurements cannot establish a frame-time spike.

- `153731` (ec674c5) recorded 428 for the chain, 35 for victory observation and 165 for campaign.
- `164535` (eb7e553) recorded 451, 37 and 169 respectively.
- `182515` (07c724c) recorded 630, 212 and 158 respectively.

The largest change is in `bkill.build_bkill_tick`. Different play and bundled changes prevent causal
attribution. Instrument [cost.py](../tools/rules/cost.py) for actual scan passes, candidates reaching
each expensive test and time spent in field selection, forecasting and finish calculation. Existing
chain call counts include early returns. The new capture power test is a hypothesis to measure.

- Respect the existing `VH_T` scan throttle and landing invalidation. Inside one scan, collect live
  captures first, then evaluate reusable village facts once per subject and permitted perspective.
  Cache expensive power checks lazily after cheap eligibility and time bounds. Recompute cumulative
  Authority, prior picks and arrival order per slot. Avoid allocating unbounded per-army maps.
- If duplicate public work remains, compute only common observations once per simulation interval.
  Keep faction decisions and proposals on their own schedules. Do not cache a decision across a change
  of owner, visibility, war, supply, mission membership or forecast horizon.
- Profile [healing](../tools/rules/heal/destinations.py) next. The latest run made 597,209
  `hook.unsafe` calls. Reuse shared threat components within one evaluation pass only. Self exclusion,
  route crossings, sticky destination and current rally danger remain specific to the candidate.
- **Accept** a performance-only change after equivalent-input comparisons preserve results, both
  boots pass frame and chain checks, and repeated matched runs improve measured cost without losing
  responsiveness. Report scan counts, mean and upper-tail window cost, simulation speed, memory and
  log volume separately. Instrument per-update maxima if stutter is the complaint.

## 5. Decide when to break a military commitment

Start with ordinary village Defense taking units from a marching Annex. Keep the existing rules for
minor raids, worm escapes, recovery, protected base marchers and imminent main-base loss. Check the
base case in [COMBAT-PUSH](COMBAT-PUSH.md) before extending concentration to other missions.

**Why the distinction matters.** Harkonnen sent three Annex orders to Odnun in the latest game.

- Order 41342 lasted 72 seconds. Defense 43087 shared four of its five remaining units
  (`ocan` L59418, cancel L59420). This is a credible diversion case.
- Order 55306 lasted 51 seconds. A priority-5 overlap, several Defense orders including priority 10,
  and `AIOrder.removeUnit` occurred together (L70053–70085). Attribute the individual removals
  before deciding which one mattered. An `ocan` row can precede a successful keep.
- Order 68572 lasted 30 seconds. `AIOrders.onEvent` cancelled it on the tick Diplomatic Congresses
  changed Harkonnen–Fremen from war to peace (L91182–91193). A military override here would be wrong.

First extend [strategypush.py](../tools/strategypush.py) and [ownership_report.py](../tools/ownership_report.py)
to join `ocan`, `uleave`, `tkeep`, `stop`, `end`, `dtrt` and council outcomes by session, order and
affected parties. Separate observed cause, possible interference and unknown. Report elapsed time as
diagnostic evidence. Time already spent is a sunk cost.

### First behavior change

At [the Defense candidate filter](../tools/rules/heal/picks.py) in `_defense_extras`, before
vanilla selection can strip the incumbent order, handle **only** a real overlap. Reuse
[armyclaims.py](../tools/rules/armyclaims.py), [tasks.py](../tools/rules/tasks.py),
[value.py](../tools/rules/value.py) and [forecast.py](../tools/rules/forecast.py).

1. Establish the latest useful arrival at the threatened village from actual occupation or expected
   loss. Count existing cover, free responders and reinforcements already on the way once each.
   If they suffice, leave the march alone. If help cannot arrive in time, consider recovery or
   counterattack. Preserve the existing emergency path for real base danger.
2. Compare continuing, detaching the smallest viable group and recalling the mission. For each, ask
   whether the village becomes savable and whether the remaining attack still arrives with enough
   force and supply before relief. Use timely strength at each horizon. The forecast's explicit
   unit list also contains late units. Include the risk of losing a whole pre-Action order under
   [orders.py](../tools/rules/orders.py). A lost order can cost much more than the detached units.
3. If both objectives cannot be kept, compare avoidable loss, remaining objective value, victory
   deadlines, likely casualties and time to recover. An exposed minor village may be expendable.
   A village that supplies the attacking force or prevents an immediate rival win can be decisive.
   Do not invent precise probabilities from raw power ratios. With uncertain evidence retain the
   current viable plan and re-evaluate on a material change or a stalled advance.
4. Compute the decision once per conflict, then recheck membership before dispatch. Preserve live
   engine bookkeeping, [command paths](../tools/rules/commands.py) and emergency ownership. Release
   claims on rejection or withdrawal. Keep [board.py](../tools/rules/board.py) observational. Its
   aggregate budget does not establish which individual armies can meet both deadlines.

**Proof.** Record the competing order IDs, power arriving on time, chosen detachment, remaining
attack power, defense result and both objectives' eventual outcomes. Compare interruptions per
contested march, progress after diversion, and villages saved or lost. Include rebellions with spare
troops, a real takeover, an unwinnable defense, enemy relief, an ally withdrawing, worm separation
and a forced truce. A reduction in cancellations alongside more decisive home losses is a regression.

## 6. Apply the same reasoning to coalitions and debt

Ship these independently after the relevant readers and commitment checks are trustworthy.

**Coalition.** At L96245–96257, Lardah had 1,326,781 potential pooled power. Fremen actually had
334,175 gathered plus 605,147 partner power against a need of 1,222,019. The shortfall was 282,697.
Harkonnen saw zero gathered partner credit on its earlier pass. The evidence supports a failed
concentration opportunity. It does not show that sending the available units would win.

- In [vstrike.py](../tools/rules/bkcamp/vstrike.py), `vs_credit` checks the village, freshness and
  hostility toward us. Revalidate current ownership, that the contributor remains at war with the
  owner, and that its commitment still applies. Invalidate on peace, elimination, target change,
  withdrawal or expiry. Keep free, gathered, sent and arrived strength separate.
- The first participant currently selects the shared target from its own approach. Compare feasible
  arrival windows across participants before locking that choice. Start with observable commitments
  or intentionally communicated offers. Do not query another player's private orders. Treat a partner
  who only shares an enemy as uncertain. Keep a safe independent fallback for humans and vanilla AI.
- In [muster.py](../tools/rules/bkcamp/muster.py), retain the existing synchronized departure.
  Bound waiting by the last useful departure and evidence of progress. If a necessary member cannot
  arrive, reassess a weaker target or release spare forces. Preserve an executable base attack.
  Measure time waiting, simultaneous arrivals, actual territory denied, exposed losses and missed
  base opportunities. Separately review whether a vote or truce changed the value of continuing.

**Debt.** The ten Smuggler `soldis` results at g2500.61 (L33073–33082) were successes. Net income
began at −58. Removing ten units may have been necessary. Their positions differ, and the archive
does not establish that all ten defended Qafdud. [solcarry.py](../tools/rules/solcarry.py) already
credits successful disbands incrementally. The missing comparison is the cost of the force removed.

- First check the new carry model on the current revision. If the problem recurs, annotate the
  candidate's reachable threatened sites, live commitments, and power remaining before relief.
  Prefer cuts that preserve a viable defense when they cover the same deficit. Compare confirmed
  incoming funding, avoidable spending and tax-safe sales. An unaccepted trade pays nothing.
- Reassess after crossing a military viability boundary. Permit necessary cuts under persistent
  insolvency. Track debt duration, missed taxes, lost production, emergency rebuilding, recruit
  and disband cycles, casualties and survival. Do not infer success from fewer disbands alone.

## 7. Keep structural changes small and verifiable

The audit found 189 rule modules, 179 importing `rules.common` with a wildcard. The 1,300-line module
check passes while `_annex_value` alone spans 1,272 lines. Python source length and the emitted
HashLink call stack are different risks. The two g66 crashes make the distinction important.

- Move one domain concern at a time. Start with peaceful capture eligibility and affordability.
  Remove the lazy dependency from `common.py` to council policy when its callers migrate. Use explicit
  imports in the extracted code. Split candidate observation, evaluation and dispatch in the existing
  packages as those areas change. Preserve module names used by diagnostics.
- Document ownership beside each new shared map with its writer, key, perspective, validity and
  release path. Prefer an existing owner and a short-lived result. Extract Python emitters before
  adding runtime calls. Check combined frame depth when a runtime split is required.
- Separate pure moves from changes in emitted behavior. Apply the [README checks](../README.md#code-structure-and-refactor-checks)
  including byte identity on both boots for pure moves. For behavior changes run `bcheck`, the
  relevant correctness checks and live comparisons. Keep offline assertions on visibility, legality,
  accounting, ownership, cleanup and logging. Leave rankings, army sizes and preferred tactics open.
- Record one hypothesis, competing explanation, metric and harm to watch in
  [strategyexp.py](../tools/strategyexp.py). Cite archives and verdicts. If a case never occurs,
  mark it inconclusive and use a focused scenario. Revert the isolated behavior change when the
  observed cost outweighs the benefit. Retain independently useful diagnostics.

### Research basis

Local engine readers and effective data establish game mechanics. The following references inform
the evaluation design only.

- [Agarwal et al., Deep Reinforcement Learning at the Edge of the Statistical Precipice](https://arxiv.org/abs/2108.13264)
  motivates reporting uncertainty when runs are scarce.
- [Tuyls et al., A Generalised Method for Empirical Game Theoretic Analysis](https://arxiv.org/abs/1803.06376)
  discusses asymmetric multi-agent comparisons. Preserve the faction, seat and opposing lineup.
- [Flynn and Peters, Use of the bootstrap in analysing cost data from cluster randomised trials](https://pubmed.ncbi.nlm.nih.gov/15550169/)
  illustrates the limitations of resampling with few independent clusters. Use four seeds for screening
  and withhold precise confidence claims.
