# AI design policy

Use this guide when changing how a faction plays. The aim is to win a skirmish against an opponent
who adapts. Judge a change by what the faction gains, what it spends and what it leaves exposed.
A successful order, a higher score or fewer retreats can each accompany a worse result.

**How to read this file.** Sections 1–2 and 6–7 guide design. Sections 3–5 describe the current
implementation and identify gaps. The code defines tuning and engine behavior. Preserve explicit
player choices when changing heuristics. See [current work](../progress.md) for open checks,
[engine facts](REVERSING.md) for hook details and [match evidence](TESTBED.md) for measurement.
Paths below are relative to [tools/rules](../tools/rules/) unless specified.

## 1. Principles

1. **Find the first failed decision.** Trace one opportunity from eligibility through selection,
   assignment, accepted action, arrival, result and recovery. A press with no order needs a different
   fix from an army that arrived too late. Identify a competing explanation and the observation
   that would distinguish the two.
2. **Compare feasible alternatives.** Include continuing the current plan, waiting for a specific
   dependency and spending the same resources elsewhere. Consider time to benefit, value retained,
   losses, exposed territory and the opponent's next opportunity. A safe action that arrives after
   the deadline cannot solve the threat.
3. **Keep the same facts across decisions.** Share visibility, ownership, ETA, threat, cover,
   supply and value calculations. State the question and horizon at each call site. A reserve that
   can reach a village by the end of occupation may still miss the initial fight.
4. **Commit while the premise holds.** Name the desired result, who can act, the next observable
   progress and the conditions for release. Recheck on material change and bound stalled waits.
   Repeatedly writing a command or renewing a claim is no evidence of progress.
5. **Resolve actual conflicts.** Protect the main base and the force needed to hold home. Allow
   independent tasks when they do not compete for those armies, resources or deadlines. When
   a village cannot be saved, compare extraction, a counterattack and defending the next position.
6. **Fix the producer of a bad decision.** Correct an impossible candidate, stale fact or missing
   transition before adding another veto, multiplier, timer or command writer. Prefer a local
   correction in the existing owner. Generalize only when several callers need the same fact.

### Settled decisions

Reopen one only with new live evidence that contradicts the rationale below; each was changed back
and forth before settling.

- **No behavior switches.** A change is the behavior, a live match judges it, git reverts it. Only
  `VANILLA_FACTIONS` stays as configuration.
- **Hegemony finish** uses the listed payable tax steps, then a flat rate of 1000 per 25 days; no
  observed-rate window (observed windows misread early jumps and step on baseline rotation).
- **A capture slot of the finish forecast is a village the faction's power can take.** Capture
  scanning skips enemy villages below the launch bar (`siege.emit_fc_bar` / `emit_fc_ratio`),
  neutral villages below `SIEGE_KEEP_BAR`, and villages another faction besieges. Peaceful
  Annexation (neutral, Atreides) needs no power test and live orders stand. The faction caches
  its own power test in `vhweak`. Public forecasts treat hidden army strength as unknown.
- **A sitting hegemony leader at the late top keeps the role** regardless of rate ETAs, and
  `accelerate` requires our own finish no later than the leader's (`SELF_RACE` 1.0; unknown own
  finish never races).
- **Campaign reach.** Entry requires reachable power `Pm`. Launch, re-arm and village pressure
  use `Pm` solo or `max(Pm, M)` in a coalition. Solo forces exclude unbound passersby.
- **The go leaves as one stack.** A normal launch requires both reach and coalition mustered
  power `Mc` (eligible armies inside each member's staging circle) to meet the final launch
  threshold. An anvil opening or a muster timeout allows an earlier departure if enough
  strength is already staged. In-place re-arm (`p_rearm`) keeps its own dispatch test.
- **The base outranks the village.** Leader-village presses yield to a live campaign past attrition;
  only armies refused by the arrival gate or released as spare (§5b) take a leader village. Strike
  mass bars scale with `sqrt(base life ratio)` (damage ~ `N^2`); do not retune as a flat ratio.
- **One owner per army per order stage.** `spos` stamps its step and micro yields; Flee Move ends
  at arrival; capture leash owns its occupier. Fix conflicts in the owner, not with a second writer.
- **Dead armies and structures are handled at the producer.** The slot test (`common._slot_test`)
  in heal, Resupply, strand and muster replaced `hbad` / `heal-dead`. `noRender3d` stays removed.
- **No gate on assassination at peace.** Order-war checks ask only for `ArmyFight` / `ArmySiege`;
  assassination does not require war.

## 2. Decision layers

| Decision | Owner | Boundary |
|---|---|---|
| Which win is imminent and how should we respond? | `bkill.py`, `victory.py` | Identify a route, opponent and deadline. Check what actually changes the plan level. |
| What should spare force do? | `strat.py`, Annex scoring, raid, hunt and defense rules | Identify an actionable target and the resources available after home needs. |
| Who goes and when? | Order pickers, `tasks.py`, rally and `bkcamp/` | Check eligibility, claims, route, supply, arrival and release. |
| What should an army do now? | Engine order phases, micro, retreat, strike and worm handlers | Respect the mission, handle local danger, yield control on recovery. |
| What can we afford next? | Economy, building, recruitment, doctrine and operations rules | Account for stock, income, commitments, legal options and opportunity cost. |

Keep external goals at the strategic boundary. The game must continue without a provider.
A recommendation, forecast or log row has no authority unless an identified consumer acts on it.

## 3. World model

### 3a. Intel and force

- Use `intel.py` and `world.py` for hostile armies. Respect faction sight, detection and ageing
  sightings. A seen boarding point is available to memory. A hidden landing point is not.
  Do not feed spectator rows, another faction's private information or testbed macros into play.
  Existing vanilla readers can have wider knowledge. Check the actual reader before claiming parity.
- Keep neutral raiders targeting us distinct from nearby raiders fighting someone else. Use
  surveyed cover, siege state and the appropriate owner estimate. Resolve turret silencing inside
  `aimod_cover`. Count a battery once. Underworld HQs on hostile land do not make a safe home.
- `aimod_pw` reads current combat stats, including life. Avoid a second blanket health penalty.
  Use `travel.py` and the trip budget for availability. Check actual supply to reach, fight and
  recover, including hostile terrain, transport prerequisites and a fallback if a ride fails.
  Low supply can limit participation without reducing current damage.
- `forecast.py` has **two different friendly-force contracts**. With null units it scans by ETA
  and excludes distant military commitments. With an explicit array it counts those armies in
  full regardless of ETA. In both paths the time horizon affects enemy reach. Neither path proves
  that the chosen army group will arrive together. Do not silently change the array contract for
  every caller to fix a single use.
- Separate committed, available and present strength. If timing matters, compare unique army IDs
  at first contact and at the objective deadline. Exclude incompatible commitments, account for
  travel and distinguish support that could join from support that was ordered. Compare the estimate
  with actual arrivals before tuning ratios. Count coalition help once. Use the raw enemy side
  when allies already appear in the friendly sum.
- Read `fco`, `fct` and `fct_raw` immediately after their forecast. A later call can overwrite
  them. `FC_NONE` also serves as a fallback. Check missing sides and traps before interpreting
  a large ratio as overwhelming strength.

### 3b. Diplomacy goals

Use live relationships and legality checks; revalidate on war, truce, defeat, ownership change or
coalition change. Protect coalition partners from border wars, weighing occupation loss, peace grace
periods, Influence and threat. See `peace.py`, `dmz.py`, `tension.py`, `bkill.py`, `pairs.py`,
`roleplay.py`, `offercap.py` and `dipobs.py`.

- **Roleplay declaration bans (`roleplay.py`, `goals.py`).** `forbidDeclaration` gates every war
  ask (`pairs.py` `war()`, order-completion war, Marauders Raid). Table `rptab` holds scenario
  (`scn`) and adviser (`adv`) entries; adviser updates replace `adv` only (requiring non-stale
  `baseRevision`), cannot shorten/remove `scn`, and reject vanilla factions. Truce/ForcePeace stay
  unaffected.
- **Safe callbacks and drafts.** An order targeting a peace faction returns `Invalid` unless war
  declaration succeeds (no double declaration on trap). Senders preserve unsent trade drafts;
  interrupted trade answers return `Invalid` without replay.
- **Producers propose, one dispatcher acts (`pairs.py`).** `dmz`, `pguard`, `bkprop`, `fpeace` and
  `standpact` write per-pair proposals; `aimod_pdec` makes at most one engine call per directed pair
  per pass: `bk war > coalition pact > force peace > pguard war > dmz war > standing pact`.
- **Shared stance and peace gate (`pairs.py`, `peace.py`).** Both share `aimod_pstance` (public
  state and own maps only):
  - Coalition partners (publicly at war with our targeted leader or holding an offered coalition
    pact) are never war targets; the leader gets no truce or force offer.
  - Hold wars for `PD_HOLD` s after our offer; skip coalition offers while theirs waits in requests.
  - Auto-confirm incoming coalition pacts only for exact 1-for-1 `ImproveRelations` (no resources
    or agents); other offers use vanilla valuation.
  - During `intervene` / `disrupt` / `deny`, non-leader wars wait (`why plan`), with no ally or
    tributary exception.
  - Bought ForcePeace holds against `dmz` / `pguard` / order wars while the saved structure stays
    ours (`why bought`); coalition pacts hold while our decision targets that leader.
  - Vanilla order-completion wars route through `aimod_pdec` only for `ArmyFight` / `ArmySiege`;
    `Move`, `Investigate*` and `SendAssassin` complete without war.
  - Refused calls wait on the exact blocker (grace + 1 step, fresh quote Influence,
    `UnitsInEnemyTerritory` until last army leaves, or pending offer window).
- **Treason guard (`army.py`, `commands.py`, `micro.py`, `pairs.py`).** Peace/tribute partners are
  excluded from Defense enemy groups, worm tests and Action `isEnemy`. Every hostile `doAction`
  checks `get_diplomaticOwner` and refuses non-war targets; Action orders on a new peace partner
  cancel immediately.
- **Own base under a coalition (`peace.py`, `pairs.py`, `council.py`).** When our active main base
  has an at-war besieger, `aimod_fpeace` picks the eligible besieger with cheapest pact quote
  (tie-break: farthest `bkd`) for `PK_BREAK`, escalating to `PK_FORCE` if force-capable and
  unanswered for `PD_HOLD`. Whole price is reserved in `brsv` ahead of ballots, Annex floors, trades
  and non-plan wars (Diplomatic Congresses spared). Members accept an exact leader pact only if they
  hold no siege (`psh`), another faction remains at war with it, `bkd` > `PEEL_ETA` and Hegemony <
  18k (`LATE_HEG * LATE_KEEP`). Resource bribes are never confirmed.
- **Offer cap (`offercap.py`).** Caps vanilla resource offers to `min(ceil(requestedWeight /
  unitWeight), ceil(0.5 * stock))` (keeping the 10-day Spice guard); never add a second tax estimate.
- **Trade funding gate (`dipobs.py`).** During `intervene` / `disrupt` / `deny`, block sends and
  refuse incoming deals giving any `FEED_RES` or `FEED_AGREEMENTS` to `vtgt` or nearest finish
  within `SOON_FEED_D` (40 d). For any faction regardless of response, block funding any late racer
  (>= 18k Hegemony and ahead of us). Sole exception: receiving Spice when next contract is due
  within 10 days and stock < cost. Peace/safety treaties exempt.
- **Truce from a racer (`peace.py`).** Refuse treaties from an at-war faction >= 18k Hegemony ahead
  of us unless our structure is besieged (coalition partners exempt).

## 4. Plans, ratios and triggers

A mission may span several engine orders. Direct campaign commands can also have no engine order.
Reuse the existing order, target and claim maps. Add persistent state only for facts that must
survive across decisions, with a clear owner, lifetime and cleanup path.

| Situation | Decision |
|---|---|
| Choosing a target | Check action, owner, affordability, route and available force. If the best candidate is blocked, compare the next feasible choice with a bounded wait. |
| Assigning armies | Keep an assigned member in its own mission's accounting. Remove it from competing budgets. Verify that an order was actually created. |
| Travelling | Recheck arrival against enemy relief and the deadline. Reinforce only if help can change the outcome. |
| In contact | Compare finishing, screening, splitting, retreating and the cost of leaving. Use remaining occupation time and the units actually fighting. |
| Interrupted | Retain recoverable intent. Resume only if the target, owner, order phase, route and deadline still fit. |
| Stalled or finished | Release obsolete state. Record the cause and retry when it changes. Give persistent failures bounded backoff scoped to faction, action and target. |

Entry and continuation can use different margins because changing course costs time and position.
Require a reason for a reversal. A timer can request reassessment or end a stale reservation.
Its expiry alone establishes neither safety nor defeat. Tune the named constants in their owning
module or `thresholds.py` only after identifying which gate produced the observed result.

## 5. Priority and ownership

**Public reads only (coalition and peace gate).** Recheck the current plan and public wars on every
decision. A partner must still be fighting the leader we target. Voluntary campaigns have no
automatic partners. A previous offer cannot restore a partner who now threatens victory. Keep the
pending-offer war cooldown. A former target blocks a coalition offer for `TRUCE_PREV_TGT_T` after
the last relevant target or stall record.

Record a defensive exception (`pbs`) only for the faction besieging or occupying our own structure.
A main base takes priority over villages. Only a main base under attack by the plan's target lets
that target's offer through to vanilla on defensive grounds. Protect our direct occupations
alongside Military orders in Engage or Action (`psh`). Recheck this before sending a routine pact.
The coalition shortcut requires exactly one `ImproveRelations` on each side and no resources or
agents. Vanilla evaluates pure Guarantees of Safety. The engine confirms ForcePeace before the gate
sees it.

### Task claims

Engine order priority, mod claim priority and strategic value are separate. A high score justifies
proposing an action; it cannot grant permission to move another mission's army.

- **Priority ladder (`tasks.py`, `armyclaims.py`, `thresholds.py`).** `tasks.py` refreshes claims
  from live orders without lowering a higher live claim: `P_MAINBASE` (100, main-base Defense) >
  `P_RAZE` (90, base-kill raze / marcher) > contest hunt (80) > capture in Action / `SendAssassin`
  (70) > `P_RALLY` (65, rally gather / muster) > ordinary Defense (60) > walking siege / raid (50) >
  chase hunt (40) > Resupply / heal (30) > Patrol / Discovery (10) > idle (0). On a tie, `_claimed`
  protects a live owned campaign capture. Active non-main-base occupation keepers (`occhold.py`) are
  held against any ask below `P_MAINBASE`.
- **Single owner and dispatch (`commands.py`, `orders.py`).** Dispatch through `_move_to`, `_do_on`
  and `_order_change`. Check claim results before mutating membership or stopping orders; inspect
  live order groups and `SiegeComponent` (`Unit.aiOrder` can be empty). Before Action, extracting
  one army can cancel the group—preserve siblings per `orders.py`. Release ownership explicitly on
  retreat, emergency heal, extraction or reassignment.
- **Destination slots** are checked by `common._slot_test` for Patrol, Resupply, Discovery, rally,
  heal, strand, `rsguard` and muster to avoid cancellation in Waiting.
- **Retreat destinations** enter the ranking only after passing the slot check. A blocked village
  cannot exclude farther refuges. Nearby stranded armies can move directly to a safe position
  without needing a Patrol slot.
- **Movement orders** keep a live walk ending near the requested point or its walkable adjustment.
  Stopped armies can receive a new order. A single-army Patrol succeeds only if the returned order
  still contains the army. Only a successful rally dispatch to the same destination widens its
  arrival radius. Reserve a defender only after an accepted dispatch or while preserving
  an existing trip to the point. Check individual Patrol slots before detaching the unit.
  For a direct Move, keep the old order until the Move succeeds.
- **Shuttle feasibility.** Arrival time and siege supply use the same two distinct, live
  owned airfields and the same 20 Solari fare. For our own routes, check each endpoint
  with `canUseAirfield`. Public Hegemony estimates assume the rival can pay.
  Campaign staging and shuttle retries choose the shortest walk to usable pickup range.
  Campaign recruits need a valid, unoccupied staging structure. Check the recruiting
  base and forward airfield for usability, then prefer the shortest walk from
  landing range to staging. Only consider airfields closer to staging than the base.
  Without a usable pair, reject a direct staging walk across deep desert.
  Keep the current Patrol until a new approach Move succeeds. For `AirfieldRange`
  retries, the center must be within 350 units and the walk to the edge must fit
  the remaining 28-second retry window at the unit's current speed.
  A rally checks the ground route for a shuttle-length walk when the fare or a Patrol
  slot is missing, or when Patrol fails during dispatch.
  Walk directly only within `SH_WALK_MAX_D`, with adequate supply and a safe route that avoids
  the threatened structure. Otherwise leave the unit available for other orders.
- **Failed shuttles** to forward villages trigger a separate ground-route supply check with no
  credit for the flight. Stranded armies and staging groups check deep desert drain and reserve
  before substituting a direct walk for a rejected lift.
- **March membership (`bkstate.py`, `bkcamp/`).** Granted only on an accepted departure Move or
  explicit ring/wave admission; bound to faction, active main base and go timestamp (no timer).
  Holds at `P_RAZE` against village rescues, hunts, rallies and forecasts. Yields to emergency
  owners (rotation, opzone, fight retreat) and `P_MAINBASE` EXCEPT when: (1) `home_late` (observed
  base loss rate shows the marcher arrives after the base falls; no observed loss keeps Defense
  first), or (2) `base_raiders_only` (neutral raiders/rebels only; home armies defend). Preserves
  membership across worm holds (`aimod_wormonly`) and en-route strikes (`strike.py`). Route detour
  (`bkcamp/shared.py`) scales own-land supply credit. **Nearer ring than home:** starving march pull
  fires only while return walk < remaining walk (`LIFE_CRIT` still releases).
- **March stack, route screening and stack trade (`heal/retreat.py`, `heal/marchhold.py`,
  `heal/marchtrade.py`, `bkcamp/screen.py`).** Coalition marchers within `MARCH_JOIN_R` are judged
  as one stack (engine power scales as `n^3.8`) and held at `RETREAT + 0.01` (never over deliberate
  `0`), calling nearby and ring marchers to the fight. Finished Moves dispatch the next hop
  immediately (moving ones throttle at `BC_MOVE_T`). Route screening (`aimod_route_scr`) checks
  scouted leader structures within `BC_SCR_R` and refreshes when the target or assembly zone changes.
  Avoid intermediate zones stronger than the column and zones with worm activity first. If worms
  block that search, retry with worm activity allowed while still avoiding stronger defenders and
  deep desert. The supply gate charges the worm hold and can fall back to the plain route.
  Bad march trade (march lost `MARCH_TRADE_LOSS` of peak, worse than enemy
  and base damage pay, and local marchers < enemy) drops the hold, stamps `mbbad` and triggers a
  cohesive deliberate-`0` retreat.
- **Own-base fight hold and Defense keep (`heal/homehold.py`, `defkeep.py`).** Fights within
  `HOME_HOLD_R` of our main base or under main-base Defense hold at `RETREAT + 0.01` (except
  deliberate `0`). Base alarm empties its prio-10 pick when no real attack is active; under
  `own_base_siege`, `defkeep.py` suppresses premature no-siege-flag `Success` termination. On
  rebel-only base Defense, `dspare` leaves pre-Action sieges alone.
- **Annex payment and cancel.** Authority is charged at occupation start and refunded 100% if
  occupation decays to zero. Never hold a losing Annex to "save Authority"; enforce strength at the
  launch gate.

### 5a. Faction goals and field decisions

- **Defense, relief and contests (`world.py`, `heal/picks.py`, `rally.py`, `defend.py`, `vheg.py`,
  `hunt/`).** `aimod_stake(v)` scales defense/rally/gate bars down to `DEF_STAKE_FLOOR` (0.5) for
  special regions and Crafts Workshops; main bases are never conceded. Raider-only village
  occupations size on local threat `h`, skip rally danger, extract short-supply hunt members
  individually and spare winning local fights from Resupply pull (main-base Defense still outranks).
  Rally movement, local defender counts and Defense selection use the same arrival area
  around the structure's footprint. Keep gathered troops together until commitment,
  but let them defend the gather point itself. A paused rally can resume its timeout
  only within `RALLY_RESUME` of the last pass and `LOCAL` of the previous threat.
  On a distant front, restart the clock and choose a gather point afresh.
  During a capture race, count only mobile defenders that can reach the village on
  foot or by shuttle within the remaining occupation time plus `CONTEST_SLACK`.
  Their raw power must reach half the enemy power even when militia or guns make
  the overall forecast favorable. The `rally` race row reports this power as `mobile`.
  Gather only at live, unoccupied structures on land the faction still owns.
  Recheck the saved point when assigning recruits. If it is invalid or a threatened
  village is forecast to lose, use the main base's original recruit point.
  For a main-base Defense, use the structure named in the order throughout selection and
  termination. Pressure or old damage at a different Corrino base cannot justify a recall.
  Leave neutral raids to local defenders unless the base is taking damage, there is a
  takeover, or hostile faction forces are involved. Campaign marchers compare the walk
  or shuttle estimate with current base life divided by its recent damage rate. Without a
  fresh rate, a real defense retains priority. When sparing armies on offensive orders,
  count only defenders forecast to arrive within `DEF_FC_T`.
  Protect active investigators unless that specific main base is under siege. After
  filtering other defenders, an endangered base below 85% life may recall one occupation
  guard as a last resort. Prefer the earliest arrival that beats the observed fall time.
  A visible enemy Annex worth enough to reach `H_WIN` with Hegemony enabled takes priority over
  ordinary village contests. Check it before distance from friendly territory or an unrelated
  home defense can exclude it, including when redirecting a chase. During the 30-second
  hunt cooldown, keep checking every 10 seconds for such an Annex without an active contest
  order. It uses the home defense radius around the village and can draw from `aimod_dfree`
  (Resupply and armies down to `PICK_LIFE`). Both it and our own besieged villages use
  `DEF_HOPE_IN` at entry and when advancing from Regroup. Other active defenses still have
  first claim on their armies.
  Chase redirection and contest starts check each army's supply and arrival against the occupation
  clock plus `CONTEST_SLACK`. Stalled captures have no deadline. The fastest eligible responder
  goes first, then the nearest remaining armies that can arrive in time. In rejected `hunt` rows,
  `lt` counts late arrivals and `cm` counts timely armies rejected on combat strength.
  A contest must have a visible attacker within `LOCAL` before it replaces another candidate
  or redirects a chase. A `nogroup` rejection leaves the previous choice available.
  At dispatch, check cover at the primary attacker. During a contest keep the first surviving
  target within `LOCAL` of the village as the group's core. Drop detached runners. Release
  the order if the besieging faction changes or all targets leave. Keep a live response to
  a winning Annex beyond the usual pursuit radius while supply and combat checks pass.
  For raider relief, identify the village's rebellion, a raider occupying the village or a
  raid targeting it. Keep the chosen raid together. A neutral chase starts with the army that
  passed target selection. Other raids can contribute danger without becoming chase targets.
  When fighting raiders, count visible enemy faction armies outside `LOCAL` only if their
  current path ends inside that radius and they can reach it within `HORIZON`. Keep local
  enemies and fog estimates. Test the selected relief force against both the village and
  the target group's core, using terrain at each. Use the same threat rules during the fight.
  For moving targets, compare the available mobile force with the launch requirement,
  including known reinforcements, before replacing the current choice. Friendly turret
  cover counts for village contests. After groups split, only remaining members determine
  target visibility, hostility, home territory, contact distance and desert exposure.
  If the chase target or any selected hunter is in deep desert, require a hunter within
  `CONTACT` of the core and the `KILL` advantage. Recheck during pursuit even without enemy
  guns. A desert withdrawal leaves the area available once the target returns to safe ground.
  While an occupation has positive progress and is uncontested,
  `gather.py` leaves contest members within `LOCAL` of the village to `hunt/running.py`.
  An accepted ring move clears the old gather hold. Withdrawal walks keep priority.
  Mobile Corrino frigates honor live Military, Defense, Discovery and Resupply orders before
  independent anti-air pursuit, airfield deployment or escort. Ship survival remains independent.
- **Operation zones (`opzone.py`).** Leave Toxic Vapors / Orbital Strike when exiting saves >=
  `OPZ_GAIN` life, unless finishing a capture above `OPZ_END_LIFE`. Yields to rotation, worm flee,
  en-route strike and base-kill campaign; shares emergency hold with rotation.
- **Cease Fire on a siege target (`cfire.py`).** Pre-Action waits up to `CF_WAIT_T` then cancels.
  In Action, `aimod_cfdec` cancels only if pivoting (walk + capture of best alternative passing
  `SIEGE_FC_ENTER`) finishes before `left` + remaining gauge. Shared by campaign footholds: under a
  waited block, armies beyond `CF_KEEP_N` keepers (with one in `CF_OCC_R`) release without touching
  protected marchers.
- **Stalled Annex (`annex/stall.py`).** Cancels 0-progress Action Annex after `ASTALL_T` if target
  became owned and unaffordable, or occupied with no militia and no action. Never cancels progress.
- **Hunts, raids, supply reach and Capture mode (`hunt/`, `leash.py`, `strike.py`, `raid.py`,
  `raidlaunch.py`, `world.py`, `bkcamp/capmode.py`).** Siege launches share `aimod_vsupc` /
  `_vsup_walk` (zone-by-zone path pricing), crediting free Supply Drop only where `sdrop-trip`
  applies and clearing refused worm rides immediately. Owned-village raids charge `RAID_WALK_U` with
  return leg and abort stalled Liberates before stranding, EXCEPT level-1 `disrupt` strikes on
  `vtgt` leader villages skip the way-home term. **Reach is not a water target:** never chase Water
  floors, reach research or UHQ water bonuses for range; advance via stepping-stone captures or
  Supply Drop. **Capture mode (`bkcamp/capmode.py`)** starts after `EARLY_VILLAGES` when
  `CAP_ARMIES` free ground troops have idled for `CAP_IDLE_T`. Level-zero factions skip it during
  denial, acceleration or a close or non-Hegemony lead. Among attackable villages passing the
  Annex forecast, prefer an Annex within spendable Authority or a free Liberate against the
  leader. Rank by distance to friendly supply, weighted by `CAP_LEAD_K` for the leader. When
  neither is possible, keep a destination for stepping stones and check alternatives every
  `CAP_REPRICE_T`. A running capture keeps its destination. Falling below `RETREAT` alone
  does not cancel an Action siege at zero progress.
- **Finishing a capture (`release.py`, `occhold.py`, `bkcamp/capkeep.py`).** Releases/splits require
  uncontested own occupation, cleared militia, viable ground keeper in `ENGAGE_R`, and relief
  checked over `min(remaining capture, SIEGE_INC_T)` (`max(local, incoming)`). Lost last keeper
  tries nearest ground unit (refused rests `REJOIN_T`). *Occupiers stay (`occhold.py`):* active
  village occupiers in range above `LIFE_CRIT` / `DR_HOLD_SUP` skip Resupply pull. *Running capture
  keeps armies (`bkcamp/capkeep.py`):* skip start power test while holding siege/occupation and
  renew recorded members regardless of stamp age.
- **Expansion, Annex valuation and Peaceful Annexation (`annex/`, `siege.py`, `pannex.py`,
  `pannex_fallback.py`, `pillagecost.py`).**
  - *Siege history.* Each faction keeps its own launch order, unit snapshot, retry delay,
    failed attempts, ring tries and supply or ride failures for each target. Only a live Annex
    order with assigned units protects an ongoing attempt from focus rotation.
  - *Holds yield (`annex/hold.py`, `annex/valuation.py`):* ring and own-focus holds yield past
    `AHOLD_SOON` only if an affordable pick passes `v2 * (c2 + m) > v1 * c2` (external goals keep
    hold).
  - *Focus, pick and power drop (`annex/focus.py`, `annex/pick.py`, `annex/powerdrop.py`):* own
    focus (`goalfx` rev 0) promotes verdict-1 Hegemony slots (`hi=1`, pre-tax first), skips
    verdict-2 and runs before `areach`. Once a payable choice clears the holds, remove unpayable
    alternatives from the draw, including an autonomous focus that yielded. The pressed village,
    high external goals and `akeep` ranking retain their exceptions. A single payable choice can
    also wake the gauge after `MissingResources`. Army claims and pillage protection use the
    highest positive score after filtering and Spice priority (`acbs`). The engine draws by weight. Drop
    enemy/neutral candidates below `siege.emit_fc_bar` while another stays (press, focus, bases
    exempt).
  - *Peaceful Annexation (`pannex.py`, `pannex_fallback.py`, `annex/pannexsweep.py`,
    `annex/rivalpa.py`):* dynamic `isAbilityForFaction`; `missingResourceReserveRatio` patched to
    `0`. Unreachable neutral candidates (including focus and ownerless sweep outside vanilla's list)
    use PA without village-count gate at `reserve + PANNEX_COST`. Siege fallback prioritizes leader
    public forecast slots above denial need. Before choosing a focus, check neutral candidates
    against the rival's earliest public capture deadline. Subtract the Authority wait and neutral
    occupation time, then check whether an available army can reach the village in time. Remove
    losing races from this scan, preserving player goals and the director's press. A winnable
    race can retain its Authority hold if it leads the ranking.
  - *Drop want & Pillage cost (`annex/dropwant.py`, `pillagecost.py`, `annexstamp.py`):* non-PA
    factions with an affordable `areach`-dropped candidate boost `MSupplyDrop` for `SD_WANT_T`.
    Refuse neutral Pillage when doubling Annex cost over 90 days loses more Hegemony-per-Authority
    than loot at `HEG_PRICE`, scoped to the Annex pick or thin lists. Instill Fear and Illicit
    Methods remove the surcharge. Both still leave a village Devastated for 20 days. Keep
    the top neutral pick open if it can be funded in under `PILL_LOCK_D` (24 days including
    travel and combat). Raid uses its current pick, siege uses a fresh scored pick. Both
    use spendable Authority after reservations (`annexfunds.py`). A cash shortage, a
    directed press or an imminent live rival capture can override this timing check.
    A deliberate Fear raid still passes the nearby special-region safeguard.
  - *Consecutive village objectives (`objectivechain.py`).* After a successful Pillage,
    Liberate or Annex in Action, release the finishing order's own siege claims. Keep
    survivors with at least 60% life and 45% supply available for 12 game seconds before
    routine resupply, patrol or discovery. Read live supply after settlement. Pillage
    restores half of maximum supply before modifiers, so never assume a full refill.
    Every three seconds the winners can try a follow-up within 240 map units. Only
    these troops can join the extra raid. Include engine-listed liberation targets
    missing from the Pillage list, with no Pillage fallback on those targets.
    Require a ground occupier before ranking any raid. Defense, campaign eligibility,
    engagement strength, path cost and return budgets still apply.
    A failed scan leaves the window open. The ordinary raid schedule keeps its usual pool.
    A funded top neutral Annex with a ground survivor in reach can wake Annexation
    once. The normal siege planner decides whether to launch. Its forecast and pick
    can both use a recent winner below 90% supply if it can pay for the walk and
    militia fight. A group made entirely of ready winners can skip the friendly-land
    rally when its spread is under 32 and target distance under 240. The final path
    and supply verdict stay with the engine.
- **Combat, group focus and recovery (`micro.py`, `focus.py`, `spos.py`, `heal/`, `strand.py`,
  `rotate.py`, `rsguard.py`, `strike.py`).** Neutral fights judge fighting neutral armies in
  `FLEE_R` (`0` under `RETREAT`). Micro Flee owns until arrival (`FLEE_ARRIVE_R`, max
  `FLEE_OWN_MAX`), skipping points already stood on; capture leash and `spos_owned` own ahead of
  micro. When `drain.py` successfully sends a wounded unit home, it releases the old capture
  leash and uses the same withdrawal hold at the destination accepted by the engine.
  Chase withdrawals and resupply redirects keep the old order until the Move succeeds.
  Detach the last army before stopping its order so cancellation spares the new walk.
  Fight micro respects either walk while the army is still heading home, up to `FLEE_OWN_MAX`.
  Wounded siege units choose the nearest safe refuge within `ROT_HOME_MAX` that they
  can reach with a supply reserve, including extra drain across deep desert. Apply this
  check to every new destination and restart. Keep a live approach without requiring
  a fresh reserve. Release the rotation if no refuge qualifies.
  *Group focus (`focus.py`):* one cross-zone primary enemy per local group (committed
  campaign first, then newest order). Clear nearby defenders in arrival order. At a base,
  close escorts can join as insurance without extending the predicted kill time. A target
  needs at least one accepted or ongoing attack to earn a hold. Both group focus and
  marching strikes forget the preference after `FGRP_FRESH_T` without a renewed assignment,
  including when an order disappears. During a finish race,
  exclude units arriving after the structure falls and use `FGRP_GAIN` and `FGRP_QUICK_T`
  to limit the detachment. Count only eligible weapons in range for immediate siege damage.
  Estimate survival from the nearby screen and units in firing range. The higher Defense
  Breaches loss allowance requires a recorded cast with time left to finish. Numerical
  advantage alone cannot waive the survival check. Both options use the same structure
  damage correction until the next sample (`focusrate.py`). A diversion invalidates that
  observation window. During the first `FGRP_HOLD_T` seconds, a favorable base assault can
  finish fighting its current eligible defender. It immediately resumes the siege if that
  defender becomes ineligible. A finish race bypasses this hold. Focus respects `aimod_leave`
  and withdrawals. Regroup, Engage, gather, staging and Reposition yield to fresh targets.
  Phase-zero muster also keeps a recent micro attack while the army is still following
  that opponent within `STICK_R` and `aimod_leave` permits contact on the current leg.
  The first accepted attack starts the `STICK_MAX` limit. Cease Fire pullbacks take priority.
  An accepted Reposition blocks competing micro attacks for `REPOS_OWN_T`. After that,
  the block lasts up to `REPOS_WALK_MAX` from dispatch only while the unit is still
  moving to the same point. A stopped unit or changed path releases the extra hold.
  Respect deployables (`DEP_OWN_TTL`), safe rotation (`ROT_HOME_R`),
  and *fighting stall clock (`strike.py` pass 1b)* refreshing
  `lastSufficientPathMovementTime` for any fighting army in Regroup.
- **Worms and worm rides (`worm.py`, `ride.py`).** 3 s shared cooldown; moving armies <= 30 u from
  rock finish walking; recovery in Regroup only; `wcut` cancels 0-progress non-base sieges under
  `WORM_CUT_B`. Worm rides require `_ride_reach` flood and never spend thumpers on neutral Pillage.
- **Economy, Solari carry, buildings and doctrine (`econ.py`, `build.py`, `solcarry.py`,
  `reserve.py`, `mainrank.py`, `authbuild.py`, `need.py`, `siegespend.py`, `uhq.py`, `uhqgate.py`,
  `factions/harkonnen/oppress.py`, `orni.py`, `efc.py`).** Fill affordable CP, disband temporary units first, maintain
  scouting (`orni.py`), preserve [Doctrine](strategy/DOCTRINE.md) / [gear](strategy/ARMORY-OPS.md).
  - [Recruitment and gear](../tools/rules/doctrine.py) share one faction style for the match.
    The [army planner](../tools/rules/doctrine_plan.py) confirms changes between Field, Siege
    and Hold on strategy updates. Each change needs 120 seconds of consistent evidence
    and 600 seconds in the current mode. Both Field columns use the same gear. The
    armory can prepare an absent unit only when its known target share is positive
    and the recruitment check allows it or reports missing resources. Already owned
    and queued units stay eligible. [Air defense](../tools/rules/doctrine_air.py)
    shifts Field and Hold recruitment toward units with anti-air gear. Siege retains
    its structure damage priorities.
  - [Roster upgrades](../tools/rules/army.py) use the same composition and flagship fuel reserve.
    Only idle surplus infantry can make room for a missing higher-tier unit. Before starting
    a two-step upgrade, check that both units can be spared. Emergency CP overflow stays separate.
  - *Harkonnen Oppression (`factions/harkonnen/oppress.py`)* assumes home troops can clear rebels in two days.
    During a live base campaign's muster, attack or regroup, exclude Spice villages from
    manual casts and score the remaining candidates normally. Offices of Order cast
    automatically. Check each potential winning cast with the engine before selecting it.
    A blocked village can compete again next cycle. Even an engine-approved cast must leave
    enough Manpower for a regular infantry replacement. At 3 free CP keep the Gunner
    cost (30), at 4–11 keep the Trooper cost (40), and at 12+ require 75 before casting.
    Below 3 free CP require 40 before casting, or 28 with Cron Vatia.
    When starting Feyd's passive, value extra Influence only up to the space
    left after expected net income during Oppression. Count faster agent
    recruitment only while there is an open roster slot.
  - **Construction queues.** After scoring and recording reservations, skip villages
    with pending work unless the engine allows parallel upgrades. For main bases,
    use the engine's result for the chosen district. Drop busy pairs from this
    draw (`mdead why=busy`). Keep legal parallel builds, resource reservations
    and requests for temporary combat, occupation or stability problems.
  - **Corrino Propaganda Offices.** Require a working Refinery on Spice, a
    Crafts Workshop in a special region, a Processing Plant on Precious Metals
    or two working Economy or Statecraft buildings with direct production.
    Duplicate producers qualify. Pending offices count against the two-office
    limit. Buildings still under construction cannot qualify the site.
  - **Ecaz sanctuaries and village traits.** Score buildings using the village's
    active `Village_TraitStack_Flat` bonus plus the original application. This
    counts overlapping sanctuary bonuses. The same calculation includes
    Imperial Administration, Heir of Arrakis and active Investment Offices.
    Pending offices still count toward placement limits.
  - **Vernius construction.** When the draw picks ordinary production, check for
    a Neural Node in the same village's remaining candidates. Connect first only
    with an open slot and engine approval to start immediately. Preserve water,
    defense, special requests and a Fuel Cell Factory using the last slot.
    `nodefirst` records the deferred building and open slots. Vernius uses the
    35 and 45 free Fuel Cell targets even before doctrine selection. A possible
    future connection alone cannot suppress a factory's shortage bonus.
    Even before doctrine selection, Vernius can save up to 45 days for a
    Fusion Plant below 30 free Fuel Cells. At 10 or fewer it gets full critical
    priority. Protect five cells for drones when considering buildings with
    ten cells of upkeep. Below 15 free cells, reduce the priority of a
    Monitoring Station that would take the last village slot.
  - *Harkonnen Manpower (`factions/harkonnen/economy.py`, `need.py`)* prices production
    against 18 net per day instead of 12 to cover recurring manual casts. Below both 75 stock
    and 18 net, prioritize Recruitment Offices and the main-base Recruit Center even at
    the CP cap. During that shortage with 12+ free CP, extend the late recruitment
    bonus beyond three by one Recruitment Office per Office of Order. Buildings in
    progress count toward the limit. Water, Solari, slot and expansion checks still apply.
    Office of Order candidates, including replacements, need 4 net Water and 6 net
    Manpower per day left after the new Office's 6 upkeep. Below 75 stock, require
    18 left per day and defer entirely at 12+ free CP. Wait for any pending Office
    to finish. Spice and special regions earn the location bonus from the first Office.
  - *Base siege spending (`bkstate.own_base_siege`, `siegespend.py`, `econ.py`, `choam.py`):* active
    when main base fights below full life or threat within `SIEGE_NEAR_R` (250 + 20 s) fails base
    defense forecast. Suspends `stake` CHOAM buys and non-Military / non-Plascrete-Factory builds
    (Authority kinds only if valuable), boosts Command Post and `defend` research; recruiting/gear/ops
    keep running.
  - *Solari carry (`solcarry.py`):* 3-day vs 10-day structural net. Spends (`sol-recruit`,
    `upkeep-pick`, `uhq-gate`, `bmkt`, `chstake`, `reserve.reach_net`) read **lower** mean;
    `sol-balance` sheds on **persistent** (higher) mean when net + stock / `NEED_DAYS` < 0,
    crediting `Success` disbands only (committed / Action / base-siege armies last or exempt;
    `sol-recruit` exempt during `own_base_siege`). Lasting upkeeps ignore positive stock and
    subtract `reserve.held`; recruits debit upkeep immediately (`sol-buy`). Refinery upkeep nets
    against expected harvester Spice-to-Solari income; Command Post is exempt.
    Keep one paid combat unit for recovery. Keep two if a detected assassination is active
    or removing the full candidate roster would still leave daily income at zero or below.
    A rejected disband leaves the survivor count unchanged. Prefer cutting an idle elite
    before a committed defender. Siege specialist protections still take priority. These
    limits apply to Solari cuts only and create no new recruitment exception.
  - *Resource reservation and need (`reserve.py`, `need.py`, `econ.py`):* highest-valued pick
    payable within `RESERVE_DAYS` (20 d) at `reach_net` reserves whole cost (`rvs`/`rvc`/`rvq`)
    against lower builds, CHOAM stakes and trade gives, resetting `bstk` while saving. Ignores
    shortfalls from higher vanilla reservations; fast-payback Plascrete factories exempt on
    Plascrete; battery/Airfield bonuses compare tactical worth `tdv` against holds. `need.py`
    expands target rate/bank by waiting shortfall over `NEED_DAYS`, treats stock above bank as
    income, prices `CommandPoint` and caps Manpower value at cap room.
  - *Main-base ranking and Refinery reservations (`mainrank.py`, `authbuild.py`, `build.py`):*
    `Main_*` carries `aiPrio` 5 (above Refinery's 4). `main-rank` scans all districts, adds
    `MAINB_RANK` (extra for `Main_Command` at CP cap, extending horizon to `_days_left` while
    structural net > 0); `auth-build` boosts Authority kinds when `auth_bound`; `mdead` drops
    `Main_*` picks with no district slot or unusable benefit (Influence cap/charter kinds
    without cap pressure or council plan). The Recruit Center and Military Academy stay
    eligible at the CP cap. *Refinery full-village
    demotion (`build.py` spice-first):* checks affordability at `REFINERY_PRIO` (4) so existing
    Refinery reservations do not block freeing a slot for themselves.
  - *Underworld HQs (`uhq.py`, `uhqgate.py`):* weighs Authority against delayed Annex and
    foothold/chain need; `uhqgate.py` overrides vanilla Solari low-goal refusal when stock covers
    price and carry stays >= 0 after price / `NEED_DAYS`.
- **Operations and assassination (`ops.py`, `opsbrain/`, `sdrop.py`).**
  - [House loadouts](../tools/rules/factions/espionage.py) determine the Spacing Guild target.
    Keep one agent for Supply Drop. With six or more agents and a level-two Guild mission,
    staff two unless Tessia reduces the requirement. Agent scoring and transfers use the same target.
    Defense Breaches staffing, coalition readiness and purchases all use Landsraad 2 or 1 with Tessia.
  - [Rival postings](../tools/rules/opsbrain/postings.py) keep earning Intel through target changes
    and routine rerolls. Count agents on all living rivals, including those at peace, toward the
    wartime income goal. [Transfers](../tools/rules/opsbrain/agents.py) prefer domestic surplus
    and normally leave at least one agent on each rival. A detected assassination permits a
    defensive reroll. A level-two base campaign missing Landsraad staffing may take the last
    producer as a fallback outside an active assassination.
  - Piter reduces the 300 Intel surplus and 200 Intel mobilization thresholds only for missions
    with recorded sacrifices. One sacrifice reduces the thresholds to 255 and 170. Further
    sacrifices leave minimums of 240 and 160. The engine quote still determines affordability.
  - [Operation buying](../tools/rules/opsbrain/buying.py) reuses the selected loadout to restore
    missing offers. Scan available operations once for restoration and only if a requested
    offer is absent. Only loadouts with a war condition need to look for an opponent.
    When the first choice costs more than 100 base Intel and remains on offer, protect its
    current quote. Decoy Thumper qualifies for Fremen alone. Atreides has a separate Cease
    Fire reserve. Defense, assassination priorities and urgent Supply Drops keep their exemptions.
    During an actual or imminent main-base siege, keep the operations that receive a
    defense score through the offensive campaign and assassination spending filters.
    EMP needs a visible hostile mechanical unit near a base for this exemption.
    Affordability still uses the engine quote, ignoring resources with no charge.
    Campaigns cannot evict these held defenses to free a slot. Cell Search can still
    take a protected slot as a last resort. Spending at home can delay the next strike.
  - **Wartime operations.** A war-only purchase requires at least one opponent
    still in the game. A defeated faction can retain its war relation.
  - **Vernius operations.** The Ixian Core already tethers nearby drones. During a
    main-base alert, defer new Ambient Connection purchases. Keep an unused copy
    through the 15-day sweep for off-grid fights. A campaign or Cell Search can
    still reclaim that slot. Buy Supply Drop for a level-two campaign or, outside
    a home alert, a fresh request from a payable Annex beyond supply reach.
    Before budgeting for a new drop, freeing a slot or buying it, require a
    controllable non-mechanical ground fighter with supply capacity.
    For a base assault, wait for a committed wave in contact at the exact
    campaign base before using Ambient Connection or Hidden Backdoor. Require
    two fighting mechanical units in the region and within the assault radius,
    friendly and off-grid for Ambient Connection or visible enemies for Hidden
    Backdoor. Separate field battles can still qualify on their own.
    For Empirical Data, count visible fighters in their actual regions. Try the
    largest eligible engagement with at least six fighters first. If the engine
    refuses, try the next region once, in descending order of fighter count.
  - **Fremen distractions.** Awaken the People targets a reconned village of
    the siege opponent at least two regions away. Exclude our own sieges and
    occupations, existing rebellions and jammed regions. Try the nearest
    eligible village first and skip rejected targets for the rest of the pass.
  - [Smugglers extraction](../tools/rules/factions/smugglers/operations.py) assesses the battle
    at the fight or siege target and the rescue at the region's village. Count nearby owned
    ground combat troops in the siege zone or fighting in the field. Check the walk to the
    circle edge at current speed. Once open, recheck the village effect and time left.
    An accepted Move can replace Resupply after path planning. The idle walk home yields
    inside the circle, on a viable approach or briefly while a new Move gets its path.
    For stranded troops, compare discovered sites by the combat power that can
    reach each circle. On equal power prefer the shorter maximum distance.
    A refusal lets the next eligible site compete in the same pass.
  - *Affordability, reserves and sweep (`opsbrain/buying.py`, `ops.py`):* drop candidates exceeding
    stock after reserves (kit, Atreides `CF_INTEL` 500 posted to trade pool, assassination). Kit ops
    and loadout ops >= `OPS_KEEP_INTEL` (200) survive the 15-day sweep.
  - *Slot arbiter, preparer and casts (`opsbrain/slots.py`, `opsbrain/designate.py`,
    `opsbrain/assassin.py`, `factions/harkonnen/vapors.py`, `opsbrain/ceasefire.py`):* frees slots in order:
    expired Cell Search > detected assassination (blocks others, requires Solari for quote, skips
    `CellFound` villages) > campaign Supply Drop > designated preparer freeing non-`KEEP_BK` slot
    for Defense Breaches. A campaign cancellation requires an unlocked replacement and enough
    Intel and Solari for its current quote. Only live attackers of the same base
    coordinate Defense Breaches. A fresh report of an operation in preparation
    or held takes priority, followed by the shortest reachable funding time,
    then faction order. Clear reports on target changes. Keep staffing locally
    when no partner can fund the mission. An active assault can still prepare
    its own copy until a partner reports one. The launch timer and buyer both
    use Landsraad 1 with Tessia and 2 otherwise.
    Stop saving for a new breach, evicting operations for it or delaying a new
    assassination for it when the base is inactive, at or below 20% life, or
    the rival has a positive victory forecast of five days or less.
    Roleplay bans block Marauders Raid. Toxic Vapors requires `VAP_MIN_L`
    and `VAP_FRIEND_K` (plus base trigger); Atreides base Cease Fire fires below `OPS_CFB_LIFE` with
    enemy >= `RALLY_MIN_H` when forecast < `OPS_CF_HOPE` or base fall ETA < `OPS_CFB_FALL` (180 s).
    Check the current base forecast and damage window before considering a
    village. Keep the copy for the base while it is below the life threshold
    and losing health, or if an emergency base cast fails this pass.
  - [Combat operations](../tools/rules/opsbrain/fieldops.py) check what the mission can hit
    even with surplus Intel. Defense Sabotage needs a working missile battery or main base
    covering the fight from the target region. EMP can also hit visible hostile mechanical
    troops in that region. When defending our own base, require a mechanical attacker.
    In a siege, neighboring guns contribute to total defense but cannot justify a local cast.
    Cease Fire and jamming block both operations and Defense Breaches. During a live level-two
    muster, hold Defense Sabotage if Defense Breaches is ready and the faction has recently
    confirmed it can reach that base.
    When defending a base, Smugglers can jam an EMP affecting their guns. Poison the
    Reserves needs two nearby attackers losing supply in the base region. Combat Drugs
    and Sleeper Agents count participants in that region. Toxic Vapors weighs the
    risk to friendly infantry throughout the region against damage to nearby attackers.
  - [Harkonnen combat missions](../tools/rules/factions/harkonnen/operations.py) skip
    Cease Fire and effects already active in the zone. Combat Drugs requires two local
    infantry in a field fight or three inside the base assault ring. At a base, count
    only our troops and visible allies at war with the target. Sleeper Agents needs a
    non-temporary infantry participant on either side. Both retain the original allied
    army minimums and base cooldowns. On pillage orders, Drugs needs fighting infantry,
    opposing power of at least `OPS_FIGHT_H` and a local power ratio of 1.2–2.0.
  - [Assassination planning](../tools/rules/opsbrain/asnrace.py) ranks distinct threats by
    credible finish time, favoring rivals with existing cells. [The forecast](../tools/rules/opsbrain/asnbudget.py)
    prices remaining cells and launch per rival. Only missions paid for on that rival count.
    The plan normally staffs three agents, or two with Tessia. The latter run takes longer and
    needs fewer slots. Tessia also waives level-one prerequisites for this mission.
    Saving Intel, saving Solari and waiting for Deescalation overlap. Tactical spending must
    preserve the launch price when ready and avoid delaying a plan past its deadline.
    Required cells are part of the plan. Once a cell is planted and the target has enough
    slots, another cell can use only the surplus above the launch reserve.
    A planted cell gives extra time to retain a plan without changing the actual threat date.
    Never retarget an active run. Cancel only if even full speed cannot beat the rival.
  - [Assassin recruitment and dispatch](../tools/rules/opsbrain/assassin.py) allow early training
    after the first planted cell if the remaining Intel covers unpaid cells and launch on that
    target. Once the operation is active, a replacement can use the full Intel stock. Living
    Assassins, including those in transit, and queued recruits prevent duplicate purchases.
    Check outgoing orders after cell defense has made any diversions. Only a living Assassin
    on a valid order counts as en route.

### 5b. Strategic director

`strat.py` evaluates defense, an existing press, recovery and spare force before selecting new
pressure or falling back to expansion or harassment.

1. **Pick (`strat.py`, `pressready.py`, `joint.py`, `vheg.py`, `annex/scoring.py`).**
   - *Reach and campaign hold:* shares distance/trip checks with raid (`BK_PRESS_R`,
     `BK_ATT_PRESS_R` in attrition). From phase 1 on, a live campaign holds gate-admitted armies;
     leader-village presses use only refused or spare armies (phase-1 excess above `BC_SPARE_K` x go
     bar with no strike committed; phase-3 regroup; never phase 2). Active occupations finish;
     unstarted presses holding admitted armies drop once a go or strike starts (`strat drop why camp`).
   - *Leader village targeting:* Annex or Liberate only (never Pillage); `vheg.py` weights leader
     villages and stepping stones by special region (`HEG_SPEC_W`) and Crafts Workshops (`HEG_CRAFT_W`).
   - *Joint press and sync (`joint.py`, `raidlaunch.py`):* members post reachable power (`jpv`/`jpt`);
     shared-set villages rank first. Launched presses post due times (`jlv`/`jla`) so faster partners
     wait (`aimod_jsync`) within `JOINT_SLACK`. Out-of-Annex-range raid presses require own ready
     force plus actively pressing partners.
   - *Village reach steer (`annex/scoring.py`):* when our land is > `W = mean_max_supply * 1.33`
     from a leader village, boost neutral stepping stones in `[LV_MIN, W]` by `LV_W` and
     `(W, LV_RING * W]` by `LV_W2`, keeping stones past the denial drop only if Authority minus cost
     still covers `need`.
2. **Launch (`siege.py`, `join.py`, `fieldable.py`, `heal/retreat.py`).**
   - *Owned enemy village gate:* their side uses `aimod_dthreat` (third parties at war with owner
     count only within `LOCAL`) plus owner floor `aimod_owner_pw` (owner armies within
     `OWNER_REACH_R` counted in full). Our side uses `aimod_field` (actual siege-order pool);
     `siege-join` tops up from pool to `SIEGE_FC_ENTER` (1.2, or `SIEGE_FC_FINISH` 0.75 for a
     game-winning Hegemony Annex) and empties (`sweak`) if short. Refuses villages besieged/occupied
     by another visible faction.
   - *Airlift supply:* count an army only if the supply check to the siege target passes,
     including the existing one-hop exception. Reaching the departure airfield alone
     cannot qualify a reinforcement. The join step trusts this pool when filling the order.
   - *Neutral launch:* `siege-join` and Annex power drop use `emit_fc_bar` over `NEUTRAL_FC_T`
     (90 s) with the full fieldable pool.
   - *Incoming-force keep (`sinc`, `heal/retreat.py`):* running non-base/non-sietch sieges judge
     relief over `min(remaining capture, SIEGE_INC_T)` against `SIEGE_KEEP_BAR` (0.75); below bar
     latches cohesive `0` retreat, above bar holds regardless of militia warzone balance.
3. **Keep.** `_press_force` sums Military orders on target plus eligible spares using the full-array
   forecast; recheck overlap, late arrivals, occupation windows, new enemies and lost routes.
4. **Outcome.** Track no launch, early cancel, lost fight, completion and retention separately for
   enemy and neutral villages.

### 5c. Contact tension

`tension.py` increases the value of close border pairs and influences contest and pressure.
Check whether the position protects a useful route or structure. Avoid rewarding the same benefit
again in the threat, value and faction modifiers.

### 5d. DMZ

`dmz.py` distinguishes border villages, enclaves and targets inside our side. Preserve the
preference for a neutral buffer outside and Annex inside, the distant unaffordable exception,
coalition protection and checks on truce breaks (`dmz` observes and proposes; the declaration is
the pair decision's, `pairs.py`). Consult the current action and border tests before generalizing
an incident to all factions.

Count known border villages separately from feasible attacks. A visible neutral siege still
counts during occupation. Both border pressure and reputation proposals check each candidate
for nearby healthy combat units with at least one ground unit. Exclude empty supply bars,
occupiers, assassins, zero-power units and armies fighting someone else. Prefer a target with
enough spendable Authority before ranking village value or distance. Charge Annex for a
neutral or inside target, Liberate for other enemy villages and the early bully's enemy villages.
The dispatcher rechecks the village, troops and budget. A guard proposal also needs its
original rival still visibly taking the village. The ordinary DMZ truce veto requires a
fresh, funded response.

Voluntary border pressure and early bully selection need positive known enemy power.
Before opening a war, the early bully stages against an exposed village whose own zone
touches our territory. A visible siege by another faction rules it out for staging.
The DMZ proposal and dispatcher recheck turret cover at the proposed village because
the early target identifies only a faction. During war, a nearby village within the
faction's raid distance can also qualify for staging.

The reputation weak-flank path requires a border observation within `DMZ_OBS_FRESH` and
at least `PIV_MIN_EP` known enemy power. Recent fighting elsewhere relaxes its 1.45 power
ratio to parity. An active treaty still requires two border villages and a 1.65 ratio.
The separate urgent leader and campaign checks retain their own thresholds.

### Objective selection

`value.py` estimates economic value. `board.py` posts tasks and logs hypothetical decisions.
`BOARD_LIVE = ()`. The portfolio compares a score-ordered sum of army values against one budget.
`tpick` and `tyield` do not allocate armies or cancel launches. The score interpolates between
combat thresholds. Check its predictions separately for neutral and defended targets before
interpreting the result as a probability. Count pre-contact failures separately from lost fights.

Keep arbitration observational until a competing task would actually benefit from the same
scarce units or resources by its deadline. Compare the cost of interruption with the gain,
include travel and occupation, and check whether both tasks succeeded independently. A higher
score alone is insufficient evidence to block a launch.

### Victory planner

Three chained passes run every 10 s per faction: `bkill.py` **observes**, `victory.py` **decides**
(sole writer of `vobj`, `vtgt`, `vtg2`, `bkv` and needs), and `bkill_propose` **proposes** (level
>= 1 wars and coalition truces via `pairs.py`).

- **Two racers (`vtg2`, `bkrv`).** When two factions race past `LATE_HEG`, trailing level >= 1
  members set `vtg2` to the second racer (`bkl` or `bkrv` other than `vtgt`) for war, `ST_LEADER`
  stance and Liberate-only village denial; the base campaign stays on single `vtgt`.
- **Observation (`bkill.py`, `hegfinish.py`).** Estimates real finish days (`bkd`) and padded ratio
  ETA (`bke`) per enabled route (CHOAM from `chfin`, Governor from `cnfin`). Hegemony sums cached
  net production, next three payable Spice taxes as steps then 1000 / 25 per day, up to three
  power-valid capture slots, and a tail paced by the slower of `VH_ORDER_GAP` and Authority income.
  - The **public forecast** (`fin`, `bkdh`) uses running Peaceful Annexations and estimates future
    captures against the public Authority ledger. Military Annexes enter that ledger on ownership
    change. Rival orders and hidden occupations stay private.
  - The **private forecast** uses the faction's own orders and Authority balance. A running Annex
    has paid at occupation start. Unpaid orders share the remaining balance in forecast order.
    Travel and saving overlap, and occupation time follows both. Executing captures carry an
    overdue clock (`vhdue`) that clears after `VH_SEEN_GAP`.
  - The faction's race estimate (`bkown`) takes the earliest of its conservative Hegemony finish,
    qualifying CHOAM finish and Governor finish. A military Annex with positive progress can
    shorten the Hegemony estimate even after 15 days without a public capture. This calculation
    counts only confirmed occupations, passive production and payable taxes. It rechecks the
    occupier and action between scans and keeps any overdue delay.
- **Leader detection and switching (`bkill.py`, `bkstate.py`).** Late hegemony (>= `LATE_HEG` 20k)
  crowns by `LEAD_HEG` (3500), by `RACE_LEAD` (1) when second is also >= 20k (publishing `bkrv` as
  leader's own rival target), or by `LEAD_RATIO` without `ETA_Q` cap; hysteresis holds down to
  `LATE_KEEP` (18k) and `LEAD_KEEP` (0.5x). Imminent finish (`<= IMMINENT_D`) confirms next pass;
  otherwise hold `min(LEAD_CONFIRM, (days - IMMINENT_D) * DAY)`. Overtake needs `OVERTAKE_K`
  (0.175 x distance to 30k) + finish <= sitting leader. Nearest real finish crowns a `heg_contender`
  strictly nearest and <= `NEAR_RATIO` (0.75) of leader's days after `NEAR_HOLD` (180 s). Contenders
  and imminent/faster finishers never receive coalition truces.
- **Decision (`victory.py`).**
  - The race compares our private estimate with the earlier of the leader's consensus ETA and
    observed deadline, with one day of padding on both sides. A contested CHOAM deadline still
    limits the time available. Falling behind ends `accelerate` even before the next review.
  - Voluntary target changes require the same army, power, command and development readiness as
    a fresh launch. A confirmed unreachable front releases if no replacement is affordable.
    A routine review can retain the current front. Only enabled victory conditions contribute
    threat bonuses to voluntary targeting.
  - *Level 0:* `none`, `lead`, `accelerate` (padded ETA <= 0.8x leader to enter, <= 1.0x to keep),
    `deny` (Governor leader, or pool/cooldown-limited CHOAM leader — military-free, council counter).
  - *Level 1 (`disrupt`):* Hegemony leader or Solari-limited CHOAM leader when kill/strike cannot
    fit; wars leader and targets villages.
  - *Level 2 (`intervene`):* base kill fits (`raw * factor <= elr`, `VP_SAFE` fresh / `VP_KEEP`
    running; raw = life-scaled `VP_FULL_D` + `VP_EXTRA` per extra Corrino base + assembly). Observed
    pace replaces prior after `VP_OBS_MIN` (0.25) damage; active strikes and base Cease Fire hold
    incumbent `intervene`; between strikes, last-strike yield + `VP_REARM_S` applies when faster;
    idle clock pauses outside `intervene` and during forced peace. Rejected kills bound `elr`
    against upward slot churn unless leader loses Hegemony. The forced one-on-one assault
    applies only when the last rival has a single active main base left.
  - *Pressure (`press`):* against Hegemony leader, `intervene` also stands while next strike lands
    before `elr` (`lnd`). With 15 days or less left, a fresh strike can waive its safety margin
    but an unlaunched force must still arrive by the deadline at its undiscounted ETA. The same
    travel time limits kit waits. A missed arrival sends the force to `disrupt` (`res=arrival`).
    A Phase-2 wave already marching on the bound base keeps its own abort rules.
    Unmarched armies past `kdue + BC_PRESS_LATE` can press leader villages.
    During muster, a reachable attack reserves the launch force for up to `BC_MUSTER_MAX` seconds
    even if only a few units have arrived. After that, a viable staged force keeps its fallback
    launch. Understrength musters can release troops when their assembly rate misses `KILL_FIT`.
    Outside urgent or damaged-base windows, a short force reserves the cheapest reachable
    leader village's need first. The `press` row records the resulting base quota in `rq`.
- **Leader capture contest (`capcontest.py`, `hegsrc.py`, `raidlaunch.py`).** Members read public
  slots (`vhu*p`). At leader >= `HS_HEG`, supply-range wrapper admits counted slots into member
  Annex/raid scans; raid reaches them (plus `pa_near` within `CAP_PA_FIN_D`) at leader-village
  range, Annexing first when affordable and fast enough, else Pillaging to Devastate/abort PA.
- **War chest and diplomatic budgets (`bkill.py`, `pairs.py`).** Proposes coalition truces before
  leader war; `wrsv` reserves cheapest pending pact or legal war quote (`Success`/`MissingResources`
  only). Guard/DMZ wars wait (`why afford`) unless Authority covers the action now.
- **CHOAM policy (`choam.py`, `chbudget.py`, `chstake.py`, `siegespend.py`).**
  - **Market timing.** Every five game seconds, publish all forecasts before deciding purchases.
    When a purchase changes the pool, refresh all forecasts at the new price and holdings
    before the next buyer acts. Each faction gets one decision and receipt review per pass.
    Buyers on cooldown still report transactions.
  - **Immediate wins** take priority. With Economy enabled at 50%, an engine-approved purchase
    of `floor(total / 2) + 1 - held` shares gives a zero-day forecast for any faction. A mod AI
    buys that exact lot through reserves. Price impact and cooldown start after settlement.
  - **Immediate blocks** precede projected bids. Check each living rival against the live pool
    and its own purchase restrictions. If the smallest legal winning lot is `n`, buy
    `openShares - n + 1` shares, leaving at most `n - 1` available. Use up to the full Solari
    stock for this emergency. A partial purchase can still leave the rival able to win.
  - **Expiring cooldowns.** A winning lot refused only for cooldown gets the remaining wait
    as its ETA if it unlocks within five seconds, before the next spice report, and the buyer
    already covers the quote plus any deficit until then. The quote and pool can still change.
    Preempt a projected bid with the exact denial only when free cash covers the entire lot,
    400 Solari and three days of deficit. Otherwise the ordinary forecast rules still apply.
  - **Competing victories** limit spending when the nearest public finish is a rival's Hegemony
    or Governor victory within five days. Unless our own enabled Economy finish can meet
    that deadline, pause long bids and buy a stake only if this lot earns the bonus (`why=deadline`
    otherwise). Keep immediate wins and denials, plus blocks against a projected finish within
    five days or a funded rival within the open pool plus 20 shares of a majority.
  - **Bonus thresholds** require strictly more than 10% or 30%, including for Corrino.
    Any faction already past 10% can finish the second bonus in one available lot of up to
    five shares, even after dilution or under Corrino's wartime investment cap. The price,
    defense, army and reserve checks still apply. The army check credits refill cash already
    in the war reserve. Model price impact and cooldown income only for multi-lot paths.
  - **Forecast blocks** use the same rival for the earliest deadline, stake, lot size and
    military cash floor. Beyond a five-day finish, a large stake or open pool can only
    trigger emergency spending if the active buyer's cash plus five days of positive
    smoothed income covers its majority shortfall at its own quote. A short deadline
    can still relax reserves independently of holdings.
  - **Wartime blocks** leave the military cash floor after settlement, counting existing
    reservations once. Urgent blocks can bypass it. Critical blocks keep 150 Solari if the
    pool or budget limits the purchase to one share, except for immediate denials.
  - **Ordinary buys** take up to five shares per `CH_T`, or ten for an incremental block
    during a rival sprint or price crash. Mod AIs skip vanilla `checkCHOAMShares`.
    Emergency sales for assassination defense have separate checks in `chbudget.py`.
  - Stake factions (Corrino, Harkonnen, Smugglers) normally fund the full path after reserves,
    building holds, `CH_KEEP_SOL` and non-CHOAM war Solari (`CH_WAR_*`). Corrino can invest
    incrementally for per-percent rewards, and factions with ample surplus and positive income
    can work toward the second bonus in stages. Non-stake factions hoard to 10% only if path <=
    `CH_HOARD_SHARE` (0.75) of idle Solari. Route (requiring stake or no rival buyer) aims 45% and
    bids 50% within `CH_BID_D` (`CH_BID_PX`). Defenders buy incrementally in `block` mode when
    `CH_BLOCK_PX` and uncommitted Solari fit.

### Research requests

One API in `tools/rules/research/` (`post_research_request`, `withdraw_research_request`) over six
owners. Requests are feasible only if the remaining chain fits the deadline at live Knowledge speed;
highest-priority feasible request gets `+RR_W` (co-chain requests served together; vanilla's queue
untouched):

1. **`defend` (100):** Command Post unlock (`Main_Command`) while `own_base_siege` holds.
2. **`campaign` (`RR_P_CAMPAIGN`):** Siege Incentives at level 2 due `vkdy / 1.5` before finish.
3. **`grow` (45):** [faction plans](../tools/rules/factions/research.py) offer the first eligible
   foundation and one distinct opportunity from the current snapshot. At five structures,
   Harkonnen offers Martial Economy before Symbols of Authority and Arrakis Butchers
   in its faction opportunity slot. Assassination requests retain precedence there.
   The independent Workshop request can still win for a special region.
4. **`passive` (44):** Crafts Workshop unlock when owning a special village or expecting one within
   `RR_PASSIVE_SOON` (otherwise penalized `-RR_W`); `econ.py` values Workshops via `_passive_worth`.
5. **`cap` (42 / 35 / 41):** Command Post unlock while free CP < `CP_SHORT` (42), then `HighCommand`
   at 35 when capped or 41 when `auth_bound` (+20% Authority).
6. **`choam` (30):** CHOAM Support / Manipulation only with live `chplan` stamp; without one,
   `CHOAM_TECHS` take `-RR_W`.

### Campaign target

- **Per-faction binding (`bkstate.py`).** Each faction binds its own `vtgt` (level >= 1) and one
  active main base (`camp_base`, generation `bcgn`). Rebinding after a Corrino base falls bumps
  `bcgn` and invalidates the faction's old wave and strength reports. Shared estimates use
  public war status and same-base posts. Only living attackers still at war with the owner
  contribute to the shared wave. Mutual rivals can keep the wave alive, but only friendly
  partners contribute to the faction's own coalition power.
- **Visible support (`world.py`, `forecast.py`, `bkcamp/numbers.py`).** Credit nearby
  partners fighting the target or its local defenders, standing free inside `ENGAGE_R`,
  or moving closer with a known destination inside it. Explicit staging reports remain
  separate. A visible enemy heading into our territory or within `OUT_R` of our structures
  on home land counts at full strength for home defense even during a joint attack.
- **Kill close (`VP_CLOSE` 0.25).** Incumbent `intervene` holds a base <= 25% life if at war and
  remaining kill beats the new leader's `elr`.
- **Campaign reach (`bcrr`).** When a full kill misses the Hegemony deadline, 30 seconds of zero
  reachable power in phase 0 outside home defense shifts pressure to villages
  (`vplan res=unreachable`). Once the reach post expires, the planner checks the same base every
  `REACH_FRESH` seconds. A fresh partner post with reachable power can reopen the attempt.
  Otherwise at least three positive-power armies representing 35% of healthy combat power must
  be able to arrive. A 30-unit improvement in no-drain distance or 180 seconds since the initial
  block or last drop retry allows the planner to repeat this test with one prospective Supply Drop.
  Distance and time are tracked per faction and base. Planning can anticipate Guild staffing,
  checks the operation quote and slot availability, and respects Cell Search and protected operations.
  A hypothetical drop never changes movement routes or grants dispatch credit. The campaign
  still requires the usual muster and launch strength. A new base, a base at or below
  `VP_DAMAGED`, a held finish or a live strike bypasses the retry wait.
- **Kit wait, ETA, release and Intel pooling (`opsbrain/designate.py`, `opsbrain/buying.py`,
  `tradegoods.py`, `bkcamp/phase.py`).** `kit_eta` prices Defense Breaches Intel/Solari gap at net
  production; the ready member with the lowest ETA is `kit_preparer`, reserves Intel and posts gap
  (`bckn`/`bckk`) to goods trades. Kit waits (> `BC_REL_BACK` left, ETA > `BC_REL_ETA`) release
  armies above `1.2 * go_bar` until kit nears; if ETA + `BC_KS_LEAD` misses `KILL_FIT` (`bckf`), go
  starts without kit (`kitfit`).
- **Anvil (Plan B, `bkcamp/phase.py`).** In muster, if `Da` stays under half its running median for
  `BC_WIN_T` and leader home armies <= 2 (`bcwnl`), skip kit wait and 20 s hold once bars pass.
- **After an elimination (`State.losePlayer`).** Every reader (`bkill`, `pairs`, `choam`, `council`,
  `trade`) treats null `get_mainBase` as not standing: dead leader vacates immediately without
  `LEAD_CONFIRM`, forecast maps clear, dead faction casts no votes/reserves, villages turn neutral
  Devastated, CHOAM shares return to pool and charters end.

### Base-kill campaign

Direct commands and a shared strike against the bound main base (`bkcamp/`).

- **Phases and bars (`bkcamp/numbers.py`, `bkcamp/phase.py`).** `0` attrition -> `1` muster -> `2`
  go -> `3` regroup. The `bcamp` state and phase-change rows report final entry and launch
  requirements in power units as `pot` and `kill`. The usual exit threshold is the lower of the two.
  Gun cover scales with the square root of remaining base health. Field strength stays intact
  until the finishing window at 8% life. A launch normally needs 70% of effective defense.
  Urgency, a real victory ETA within 20 days, or prepared breaches can lower this floor.
  Timeout and in-place re-arm still test staged strength. Landsraad regeneration blocks launch.
  - **Paired operations (`paired`).** A solo attacker staging within 350 units of the enemy base
    can count Defense Breaches and Defense Sabotage together when both are complete and unused,
    the target is free of jamming and Cease Fire, both effects are absent and both cooldowns have expired. This requires
    at least 85% of a 55+ CP cap in use or a base below 75% life, and reachable power of at least
    125% of the field estimate. The second operation cuts the remaining gun estimate by 30%.
    The prepared assault uses a 480k minimum and 115% of unscaled field strength for the kit
    calculation. Existing urgency and damaged-base exceptions still apply.
- **Footholds, steps and logistics (`bkcamp/muster.py`, `bkcamp/shared.py`, `denwait.py`,
  `annex/scoring.py`).** *No-drain ground (`_nodrain_zone`):* `alliedZones` (Smugglers UHQ is NOT
  no-drain; UHQ footholds ruled out); staging, foothold gathering and `gather.py` waits stay on
  no-drain ground. *Reach & arrival by life:* footholds/steps share `_village_leg` (off-land route x
  `SUP_U` <= supply - `BC_VIL_ARR`); any village nearer base than staging is a valid step. Base
  arrival (`_arrive_gate`) projects supply minus off-land route (`aimod_rlenw`, +`RLEN_WORM_D` once
  if worm-prone) minus ring fight (waived under Supply Drop and active march pull), converting
  shortfall to dry health loss (`DRY_DEATH_D`) vs `BC_DEP_LIFE` (`BC_ARR_LIFE_DMG` on damaged base).
  Only non-mechanical armies get Supply Drop credit. Foothold selection compares the best unaided
  walk with the best eligible recipient's assisted walk. Armies >= `BC_VAN_SUP` (0.9) use actual
  supply in `full+idle` reach. All-`gfar` go members run
  muster footholds (`gofoot`). *Filtering & protection:* power tests add turret cover and skip
  unattackable villages (`canBeAttacked`), advancing on failure; third-party at-war villages rank
  after neutral/leader (never Peace partners); foothold candidates hold against neutral raids
  (`FOOT_CAND`, `FOOT_HOLD`); temporary untargetable blocks wait only if expiring within
  `DEN_SAVE_FRAC`. *Denial & chain readings (`bcden`, `bcfnt`, `denwait.py`):* cost/power/temp
  blocks post `denial_need`, dropping non-bunker neutral Annexes > `DEN_CHEAP` unless Authority
  minus cost covers `need` (lifted under `FOOT_REACH`); idle power-wait footholds and non-latest
  members add wait-accrued Authority allowance; UHQ cap holds `max(denial_need, chain_need)`.
  The Manpower wait uses the smallest power shortfall at a single village. Both `footx pb`
  (available strength) and `pn` (required strength) describe that candidate. Retreating armies
  are unavailable. Fighters count only near the objective with a current campaign assignment.
  - **Village departures (`bkcamp/vleg.py`).** Only controllable ground troops other than
    harvesters and Assassins set the supply range. A fresh assault on hostile ground needs
    55% supply and a viable walk, including inside the 300-unit direct siege radius where
    dispatch skips shuttles. Candidate strength, launch strength and rally assignments use
    the same health and supply check. Troops needing a refill stay available for Resupply
    while the group gathers. An occupier can stay. An assigned army off safe ground gets
    the marching allowance during a live siege, including a partner's siege it is escorting,
    or a fresh departure for that village and owner. Only non-mechanical troops can use
    an active Supply Drop below the reserve.
  - **Raider occupations.** At Tabpo in `20270101-012216`, Harkonnen contested a renegade
    Pillage on Corrino's land and stalled the raid. A visible occupied
    village with no occupier faction is unavailable to captures, coalition strikes,
    offensive pressure and raids. Reconsider it when the occupation ends and the village
    is attackable. This decision leaves defense of our own villages unchanged.
  - **Interrupted occupations (`bkcamp/capmode.py`).** After an accepted enemy Annex or
    Liberate, losing both occupation and siege while ownership stays unchanged clears the
    matching departure and claim. A fresh claim produces `footlost`. In that selection
    pass ordinary distance scoring adds one gathering leg to the lost village. It can still
    win, but another attempt must assemble again. Pins, bait and joint strikes retain their
    target priorities.
- **Go, march, ring and commit (`bkcamp/go.py`, `bkcamp/gobasis.py`, `bkcamp/cfhold.py`,
  `opsbrain/bkjam.py`, `warready.py`).** Stacks form on own staging and depart per army to hit
  `kdue` together. Ready power, departure timing and arrival deadlines use the route the supply
  gate selected, each army's clamped `getSpeed` and its deployment lead. Time the walk to the
  selected assembly point even on the outer rings. An army within `BC_KS_AT` of the point or
  `BC_ARR_RING + BC_KS_AT` of the base holds position with zero walk time. The first late send
  may slip `kdue` up to `BC_KS_SLIP_MAX`; non-members arriving > `BC_KS_DECIDE_T` late skip; live
  footholds delay initial `kdue` by `min(remaining village launch, BC_FH_MAX_T)`. Emergency holds,
  active retreats and worm escapes exclude armies from muster and retry power. Before a due
  time exists, arrivals must be within 600 units of the base. Early bar commits can wait up to
  25 seconds for nearby marchers even when they already count toward present power. Only
  positive-power armies present or still arriving count toward the assembly share. Ring counts
  `_ready_gate` attackers (micro `flee_owned` excluded) and commits on mass bar
  (`BC_KS_RING_M * sqrt(life) * strongest M`), `arrive`, `plateau`, `timeout`, or `melt` (reading
  `max(ring, near)` so base fighters do not trigger false melt); below floor aborts (`kabort` ->
  regroup). An `Mc`-started go with zero sends returns to muster (2 -> 1) if `bcgp` stays below bar
  for `BC_HOLD`; bad march trade regroups only if no other member remains active. *Cease Fire on
  base zone (`bkcamp/cfhold.py`, `opsbrain/bkjam.py`):* freezes go clocks, renews marchers at
  `P_RAZE` and pulls to staging while `left > walk`, resuming at `left <= walk`; Smugglers jams it.
  *Busy takeover (`bkcamp/shared.py`):* dispatch/`M`/`Pm` may take non-leader/non-foothold neutral
  Annexes (< `BC_PRIO`), Discovery, and >= `BC_TAKE_LIFE` Resupply; phase 0–1 `Pm` counts
  leader-village presses (`_leader_press`). *Member at peace (`warready.py`, `pressready.py`):*
  while peace grace > `BC_NP_BACK`, release campaign claims/marchers (`nrel`) and `rcamp` holds;
  recall inside `BC_NP_BACK`.
- **Raze, waves and rotation (`bkcamp/raze.py`, `rotate.py`).** Wave members refuse `ArmyFight` >
  `BK_ENGAGE_R` (70) from base (`wave_chase`) and re-issue `ArmySiege`. Rotation walks only to safe
  structures (`aimod_unsafe == 0`) and clears wave stamps. Late members wait for wave-2 pack bar.
  Spent strikes (`kspent`) and trade ends (`kitend`) re-arm in place or regroup.
- **Contact on the march (`leave.py`, `strike.py`).** `aimod_leave` gates en-route strike, micro Attack and raze
  return: allows in-range fire, direct-attacker response and leg blockers within `LV_BLOCK_X`
  detour fitting the strike window; refuses behind/late/off-route targets and unsafe rejoin legs.
  Judge strength using troops able to join and troops already committed to that enemy. Each
  order sends the nearest reinforcements up to `STRIKE_TO`, counting existing commitments
  toward the goal. A refusal reduces available strength before starting a new fight.
  The base assault keeps its separate whole-column reinforcement rule.
- **Coalition village strike (`bkcamp/vstrike.py`).** Level-1 (and phase-0 level-2 with unmet entry
  bar and no cost-waiting foothold) converges on one leader village `V` (Annex/Liberate, never
  Pillage), syncing departure (`vs_walk`/`vs_launch`). Before adding a stepping stone, the
  village campaign checks the leader's public Hegemony forecast. Allow six days to take
  a leader village plus 1.5 days for a neutral detour or six for a third party's village.
  This minimum excludes travel and combat. Launched packs and ongoing sieges keep their target.
  Partners report free power for planning
  (`bcvsf`), gathered power for launch (`bcvsg`), then arrived and approaching power (`bcvsa`,
  `bcvss`). Only positive gathered contributions with a matching walk report join a launch.
  Each participating faction gets a fixed departure time, delayed by at most `VS_SHIFT_MAX`
  to coordinate arrival. While waiting, its fresh gathered power can support the advance once
  and is unavailable for another launch. A change of owner or target invalidates the schedule.
  The shared agreement (`bcvsgo`) controls target rotation and raid holds. Each faction's
  `footgo` starts its own capture and retreat grace period for that village and owner.
  Each pass invalidates prior strength reports. Finish assigning troops before deciding
  whether the group can advance. Count only troops claimed for this village on this pass.
  Exclude units withdrawing, guarding another occupation or still fighting outside the
  arrival ring. On long approaches, a member outside both the gathering area and direct
  siege range counts toward our own ready strength only if its current Move ends within
  direct siege range and its estimated walk to the arrival ring is at most 45 seconds.
  A visible third party fighting the village owner inside the ring contributes
  local support. For a joint strike, use the larger of that support and the partners'
  validated strength reports so the same troops cannot count twice. Units ordered to
  regroup or refused an advance by the engine contribute no arrival credit.
  The `muster` log distinguishes the campaign objective (`tgt`) from the current village
  or base (`dest`). In `mskip`, `sp = -1` means no army failed the supply check.
  Escorts back the agreed village, keep their assignment
  in combat and use the same village supply projection as the capture force. Ground units can
  assist via `ArmySiege`. The `foot` hold expires after `BC_FF_GO_T + walk` without launch.
  Members drop non-`V` leader presses unless own spare power alone wins (`sure`).

### Trade

Covers `trade.py`, `tradegoods.py`, `pactkeep.py`, `questhold.py`, `taxreading.py` and
`blackmarket.py`. Replaces vanilla's `checkSaving/Intention/DumpTrade` for mod AIs.

- **Single tax reading (`taxreading.py`).** Shared by trade sends, incoming guards and quest holds;
  an unpaid tax past its date reads time left `0` (due now).
- **Spice shortfall and exchange hold (`trade.py`).** Projects Spice using net rate (`TR_HARVEST`
  conservative), publishing `tneed` inside `TR_WINDOW`. Trades with non-leader rivals holding
  surplus Spice and no active siege or `war_intent` (including at war) in steps up to `TR_TRIES`,
  giving the resource furthest above keeps/reserves. Refuses incoming offers deepening the shortfall
  or spending reserved Influence. `build_spice_hold` raises exchange ratio up to `1` when production
  + partner pool + up to `SPX_BUYS` affordable black-market buys cover the tax; otherwise leaves
  vanilla's sale ratio since a missed tax forfeits all stock. In the last 90 seconds,
  `spicearb.py` aims to bank the tax plus 20 Spice from the next ten seconds of harvest
  or the time remaining, whichever is shorter. This extra reserve applies only below
  the stock ceiling with at least 600 Solari. It never increases the trade request.
- **Quest hold and black market (`questhold.py`, `blackmarket.py`).** Wraps both `AIQuests`
  completion paths to defer Spice-costing subquests breaching tax cover. `blackmarket.py` buys
  `SmugglerBlackMarket` Spice (300 Solari -> 150 Spice) only when available markets and carried
  Solari close the whole gap.
- **Goods pass and agreements (`tradegoods.py`, `pactkeep.py`).** Runs when tax holds no need,
  serving one need per pass: council Influence > kit/Cease Fire Intel > goal-band Solari / Plascrete
  / Intel (`TR_NEED_RICH` lumps at Solari >= `TR_RICH_SOL`; never untradable Manpower; dumps Spice
  above `TR_SELL_AT`). Tracks per-pair acceptance from `dans` confirmations. Proposes/accepts
  agreements only without `war_intent` and when not `auth_bound` (exempting `upkeep_free` pairs).
  **Existing treaties are never broken** (50 Influence cancel cost never breaks even).

### Landsraad council and Leader ballot

Covers `council.py`, `councilobj.py`, `councilsteer.py`, `councilinv.py`, `councilpool.py`,
`councilprop.py`, `councilterr.py`, `councillead.py`, `councilden.py`, `councilspk.py`,
`councilsmart.py`, `councilgate.py`, `ballotviews.py`, `infplan.py` and `standpact.py`.

- **Objectives and Influence owner (`council.py`, `councilobj.py`, `infplan.py`).** `council.py`
  owns `inf_reserve` (`max(cnres, wrsv, brsv)`), respected by ballots, non-plan wars, PA, trades,
  charters and Standing pacts. Objectives: `deny` (Governor leader), `dilute` (CHOAM leader, own
  share < 25%), `hold` (own Governor seat), `pursue` (Governor-eligible, even with no leader if
  best route) and `watch` (reserve only when a rival is eligible). Surplus floor (`infplan.py`):
  `max(reserve + PANNEX_INF, CN_SURPLUS_KEEP * cap - income_to_council)`.
- **Ballot timing and trimming (`council.py`, `councilsteer.py`).** `build_council_commit` holds AI
  commits until every uncommitted AI places its first ballot (`cnvt`), then commits one per turn.
  Later passes skip vanilla re-spread and run `cut` (trim yes/no surplus) -> `topup` (raise short
  paid ballot up to `CN_TOPUP_MAX` once all placed) -> `lost` (drop unwinnable paid ballots,
  checking richer-rival answer; leading charter ballots never shed for non-charter objectives).
  Placed-but-uncommitted factions count `CN_TENT_MARGIN` pending rather than full remaining bank.
- **Governor and charter-slot race (`councilobj.py`, `councilpool.py`, `councilsteer.py`,
  `councilgate.py`).** Before any faction invests, the observer checks every eligible challenger,
  including human and vanilla seats. If the best bank plus vote income cannot beat the other
  living factions' combined usable votes plus tie and margin, the challenger keeps its eligibility
  in `cnest` but gets no `cnfin` forecast or Governor bid. The holder uses the engine countdown.
  A military response to a credible Governor threat keeps its council denial objective too.
  Deniers block before score 50 via `emit_pursuer_reach` (richest clicks; post-seat `LossOfRights`
  blocks only if winnable). Pursuers click in one pass, hold (`pursue/wait`) if usable votes fall
  short, and size ballots to at-war opposition reach + tie + `CN_PURSUE_MARGIN` (free-only if
  unreachable). `deny` ballots pool across uncommitted at-war factions (`fl pool`) when combined
  caps cover margin, else free votes only.
- **Surplus charters and Standing pacts (`councilinv.py`, `standpact.py`).** Above surplus floor,
  `none`/`watch` clicks Governor (if eligible) or best winnable charter (Speaker, Eye, WaterSeller;
  never Judge) with lead `emit_charter_reach`, refusing buys beaten by an eligible rival or
  `CN_NO_SHARE` ineligible No bloc. Below Standing 250, `PK_STAND` (lowest pair priority) spends
  surplus on Normal pacts (+4 Standing/council, max `SP_MAX` 2).
- **Targeted resolutions and Speaker (`ballotviews.py`, `cgwar.py`, `racewar.py`, `councilprop.py`,
  `councilterr.py`, `councillead.py`, `councilden.py`, `councilsmart.py`, `councilspk.py`).**
  *Diplomatic Congresses:* non-objective AIs score candidates by wars ended (`aimod_cgwar`: keep
  plan/siege/winning/trailer-vs-racer wars; end besieged/losing wars; third-party coalition/racer
  wars -1), backing best (tie-break: open faction votes, weakest army) against reachable worse
  rivals with cheapest/pooled votes (pooling after rival placed; counting later free votes).
  *Territory Contest (`councilterr.py`):* councils < 2; backs yes/no by special-region diff up to
  `TERR_VOTES_PER_HEG`. *Imperial Propaganda (`councilprop.py`):* Authority-bound AI bids up to
  `ex * PROP_VOTES_PER_AUTH`. *Leader ballot & charter denial (`councillead.py`, `councilden.py`):*
  runs in `cv_trim` after `cut`/`lost`; spends surplus above idle line (pooled across trailers,
  ordered by stake: non-Governor sole-candidate charter denial -> base/army/Authority votes -> CHOAM
  Malus) to aim Malus at top racer and deny Bonus votes. *Spare votes, Imperial Edict & Imperium
  Summit (`councilsmart.py`):* clear unpledged penalty self-votes (preferring leader), bid
  recognized bonuses/charters, reinforce after affordable flips, leave conflicting votes unused; on
  `Deescalation`, detected living attacker wins priority (defend YES), else defend NO for
  running/prepared assassination. *Speaker (`councilspk.py`):* rerolls `LossOfRights` while holding
  any charter.

### External capture goal

The supported goal is **capture** ([goal transport](TESTBED.md#goal-transport-read-only)).
`goals.py` validates session/revision/target, weights Annex candidates, can promote a high goal and
bounds Authority waits. Keep provider calls outside the game; local rules stay usable on silence.

**Adviser operations and delegated steering (v3/v4).** `goalspec.CAPABILITIES` lists v1–v3 ops;
`gcap` advertises installed v3 (`rq`) and v4 (`cmd`) executors. The game checks, executes and
verifies every delegated decision while local AI advises on cost and plays the rest autonomously.

Authority hierarchy (checked at admission and before irreversible engine actions):

1. **Engine & host constraints.** Current match (`gsess`), mod actor, visible facts, legal actions,
   funds, obligations, scenario bans and `HostPermissions` (`steer/interface.py`: rolling/per-deal
   ceilings; trades/truces/vote pledges delegable per seat; gifts, ForcePeace, tax-reserve spending
   and voluntary betrayal default off). Models/chat cannot alter host grants or escalate authority.
2. **Accepted commitments.** Game-owned records (`cnplg`/`cnplglk`, `TR_SEND`/`TR_PRE`,
   `PC_LIST`/`PC_DID`) enforced ahead of local scoring; forecasts, leader flips, rebels or outages
   cannot reverse them. Conflicts reject atomically with `edid`; changes need `reviseDecision` or
   host-authorized breach.
3. **Delegated decisions.** Within bounds, models may accept unfavorable prices, support rivals,
   decline wars or concede sieges; local recommendations are advice unless explicitly protected.
4. **Local discretion.** Uncommitted play stays autonomous; blocked/expired actions release only
   their own claim and never retract sent offers or committed ballots.

Enforcement points:

- **Desired state (v1/v2):** `capture` (`goals.py`); `forbidDeclaration` (`roleplay.py` via
  `aimod_rpban` at `pairs.py` `war()`, order-war closure and `ops.py` hostile ops; excludes treason,
  forced wars, vanilla actors and unguarded writers).
- **v3 requests (`gcap.rq` mask 7; [Requests (v3)](TESTBED.md#requests-v3)):** `proposeTrade`
  (`tradegoods.py`), `allocateBallot` (`ballotreq.py`), `probe` (`goals.py`).
- **v4 commands (`gcap.cmd` mask 63, slot `goalcmd`; [Commands (v4)](TESTBED.md#commands-v4)):**
  - `pledgeVote` (`councilpledge.py`): durable per-`(faction, council)` pledge (`faction`/`support`/
    `abstain` 0; multiples of 10; `maxInfluence`), locking `cnplglk`, rejecting conflicting
    `allocateBallot`, restoring on failure and verifying before commit and at close.
  - `quoteTrade` / `commitTrade` (`tradepledge.py`): read-only exact Normal quote, 1-turn `send` or
    single-use `receive` preapproval (`aimod_tcmd` ahead of autonomous trade), item-for-item draft
    check, receipts (`TR_RCPT`) and single-use `dlead` bypass (`TR_AUTH`).
  - `seekTruce` / `keepPeace` / `reviseDecision` (`peacepledge.py`): durable pair peace
    (`PC_LIST`/`PC_DID`) via Normal `ImproveRelations` (`PK_PLEDGE`, never ForcePeace) or bilateral
    incoming preapproval, enforced via `aimod_rpban` and `war_intent`, released on betrayal.
- **Shared budget & exact matching:** unified accounting across `TR_RESV` and `CN_PLG`; previews
  reserve nothing; every execution matches exact actor, peer/council, direction, terms and decision
  ID at action time (no blanket `llmActive` bypass).
- **Unsupported (not advertised):** preference/deadline objectives; `noGifts`, `noIntelTransfer`,
  `noAssassination`; "avoid economic victory" (`economic.prefer`, `.exclude`, `.purchaseBan`).

## 6. Implementation rules

- Prefer an existing engine hook when it preserves bookkeeping. If a rule takes over a decision,
  identify which vanilla writer yields and when it resumes. Respect human control and
  `VANILLA_FACTIONS` at both tick and wrapper sites. Preserve generic behavior for unknown mod
  content. Resolve data by name and check availability before applying faction-specific logic.
- Separate observation, decision and dispatch where state changes. Validate before mutating.
  A trap cannot roll back a stopped order, paid operation or accepted command. Fall back to
  vanilla only where replay is safe. After partial execution, reconcile the actual result.
- Reuse the current scan or event hook. Filter cheaply before expensive forecasts. Avoid
  rescanning every army for each candidate on every tick. If caching helps, scope by faction,
  target, horizon and relevant state changes. Bound per-entity memory and clean it on removal.
  Measure frame size, runtime and log volume separately.
- Log transitions and actionable refusal reasons with stable IDs. Throttle repeated observations
  while preserving attribution. Follow the [log contract](LOG-CONTRACT.md). Instrument a missing
  transition before inferring it from a quiet log.
- Change one causal mechanism at a time. Follow the [repository workflow](../README.md).
  Use the shipped behavior and compare revisions. Keep scenario configuration separate from AI
  policy. Preserve the named module boundaries and both boot targets.

## 7. Review checklist

1. What decision failed and which alternative could have improved the outcome in time?
2. Which owner changes it? What prevents a second writer, stale claim or retry loop?
3. What information could this faction know? Which units can actually arrive and pay for the trip?
4. What makes the plan continue, pause, resume, finish or release? What if the target vanishes?
5. What proves the change worked? Name one outcome and a cost that could erase the gain.
6. Which evidence is available? Separate source inspection, offline correctness (`tools/bcheck.py`,
   `tools/namecheck.py`), live coverage and matched gameplay results. Record unobserved cases as
   inconclusive. Never add `campaign_probe` / mock-engine / rule-behavior unit tests (enforced by
   `tools/check_test_policy.py`), and never benchmark against vanilla AI — evaluate play from
   first-principles Dune: Spice Wars mechanics (`work/data.effective.cdb`) and optimal play in live
   matches (`mod.cmd match`).

For example, evaluate a pressure fix by **enemy objectives completed and retained per game hour**,
with losses and home territory as costs. Also report opportunities, launches and cancellations so
fewer attempts cannot masquerade as better execution. Use normal-resource runs for economic claims
and boosted setups for the mechanism they exercise. A blocked victory mode cannot measure win rate.
