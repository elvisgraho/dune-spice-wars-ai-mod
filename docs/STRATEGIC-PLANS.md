# Autonomous strategy and diplomacy

Proposal for the pinned skirmish build, 2026-12-16. Based on source, effective game data, archived matches and
the design references below. No new gameplay results. The external interface currently supports one capture
goal per faction.

For implementation, start with the [sequence](#implementation-sequence). See [relationships](#relationships-that-change-during-play)
for diplomacy and [optional controls](#optional-roleplay-and-adviser-controls) for roleplay.

## Decision

**Build and judge the autonomous AI first.** Every faction must form objectives, change partners, compare
routes, recover from setbacks and finish a match with no provider, sidecar, goals file or log reader running.
Keep a small set of concurrent commitments in the game. Use queues only for facilities that serialize work.
An optional roleplay policy narrows the available choices. An optional adviser can request outcomes. The
same local rules make all decisions in all three cases.

**First playable milestone.** A faction sees a rival approaching a win, evaluates whether it can finish first,
and decides whether a truce with a second rival buys enough time to intervene. It protects the cost only
while the deal is useful, pursues an independent development, and revises the plan when the truce, target
or deadline changes. Preserve ordinary play when there is no immediate race. No new external verbs are
required for this milestone.

### What changes during a match

Suppose we are Smugglers. Atreides may finish via Hegemony at the next tax. Fremen contest our border,
and Harkonnen hold the largest CHOAM stake.

1. If our own finish is earlier, protect it. Otherwise check which Atreides scoring event we can still change.
   Seek a truce with Fremen if it releases the force needed to do that in time. Keep a fallback while they decide.
2. Fremen accept. Stop incompatible activity against them, re-evaluate the route and keep scouting. They are a
   truce partner and still a border rival. Credit help against Atreides only as it becomes credible.
3. Atreides lose the scoring opportunity. Harkonnen can now buy a majority sooner. Drop the obsolete denial
   objective, retain useful research, reassess the Fremen pact, and compare our own finish with feasible market
   denial. Starting a new war can waste the remaining window.
4. An assassination is detected. Protect the operation slot and cost actually needed for the response. Buy shares
   with the remainder if feasible. Resume displaced work from the new situation. An unrelated capture continues.

This example is a design target. It depends on verified market access and visibility. Implement the first
milestone with the existing military and diplomatic actions, then expand the available alternatives.

## Evidence that changes the design

- In the existing `20261216-190930` archive, six coalition truce attempts around game seconds 700–710 returned
  `MissingResources`. Fremen reached a truce with Harkonnen around 830. Smugglers reached one with Fremen
  around 841 and Harkonnen around 1071. Both directions matter. Track affordability and the time left before
  retrying. These rows alone cannot tell which expense caused the shortfall.
- In the same match, Atreides forced peace at 3000. The Smugglers' eight-unit Liberate order 46313 at
  Tab-Al'nun ended in Action with `Cancel` at that instant. Smugglers declared war at 3300 and launched order
  60404 against the same village at 3430. Atreides' later attempts at 5060, 5120 and 5180 returned
  `WarGracePeriod`. A temporary truce can achieve a defensive goal. Judge what the time bought and whether
  reopening the conflict was still worthwhile. This boosted run cannot establish win-rate impact.
- [peace.py](../tools/rules/peace.py) counts treaties on both sides. `nt=2` is one bilateral pact counted on
  both sides. Its coalition shortcut checks only `receiveRes.list` and `.agents`, never the treaty list or
  kinds, and skips vanilla's upkeep-trait refusal. Its leader refusal also precedes the general defensive
  exception. A distinct Guarantee of Safety deserves a different evaluation from a non-aggression pact.
- [dmz.py](../tools/rules/dmz.py) protects campaign partners in both border and Annex-contest checks.
  [common.py](../tools/rules/common.py) infers partnership from internal plan levels. Its `_bk_split`
  discounts a leader's forces only for a member with the same campaign target. Default Conflict is weak
  evidence of an actual diversion. Compare visible engagement and arrival windows before taking that risk.
- Vanilla trading is active. Offers start in `Trading.regularUpdate` (`checkSavingTrade`,
  `checkIntentionTrade`, `checkDumpTrade`, then `doTrade`). Use [ereason.json](../tools/ereason.json) to
  interpret results on the pinned build.

## Start with the actual game

Use the enabled victory rules and actual game clock. Read the effective data through
[game_data.py](../tools/rules/game_data.py) and the engine predicates. [REVERSING.md](REVERSING.md#victory-readers-and-vanillas-base-attack-path)
records verified readers. [GENERAL.md](strategy/GENERAL.md) distinguishes expert hypotheses, wiki notes, data and
code. Use those hypotheses to choose scenarios. They cannot establish eligibility.

- **Hegemony.** Default threshold 30,000. Estimate the next crossing from passive production and dated events
  such as a payable spice tax, captures and known losses. Account for travel, occupation, available Authority
  and distinct arriving forces. Avoid counting past tax jumps in a projected rate and adding the next tax again.
  Protect a scoring village or deny a rival's imminent capture when that changes who finishes first.
- **CHOAM.** The default economic win requires strictly over 50%. Exactly 50% is short. Reaching 30% once is
  only an alert record (`highestRatioPerPlayer`). Maintaining at least 30% until a date and winning are
  different contracts. Use the actual ratio, available lots, legal quote, cooldown, buying restrictions and
  changing denominator. Shares are generated at each spice report, every 25 days, adding 2-8% of the total.
  `CMarket_ShareGen_TimeBounds` is read by no function. Vanilla AI buys only from surplus and never reads
  the ratio, so it does not pursue 50%. Recheck on market changes. A tax-only timer is insufficient.
  Buying available supply may deny a rival a purchase. It need not reduce their current ownership percentage.
- **Governor.** Winning requires continuous tenure, 30 days by default and 25 in Kanly per
  `Game_Victory_GovernorDuration`. Read the current charter owner and remaining game time. Influence stock,
  standing, usable votes, votes actually cast and election results are separate facts. Usable votes are
  floor(vote income + Influence stock), and Influence is paid once at the council close. Eligibility is
  Standing >= 450 plus owning another charter. For [Fremen](strategy/Fremen.md) it also needs >= 20% of
  regions, every active sietch allied and >= 76% of sietches not devastated. The Atreides exception does not
  cover the Governor charter. The Smugglers seat only adds +50 vote income. Ecaz bonuses are free votes, not
  eligibility. A re-elected governor keeps its countdown. A new one starts 30 days, 25 in Kanly. Councils
  open every 20 days from game second 600, so a tenure always contains one council. A council after the win
  is too late to deny it.
- **Elimination.** Destroying a particular base is a separate result from eliminating its owner. The last base
  triggers defeat. [Corrino](strategy/Corrino.md) can have several. Track surviving rivals and the game's actual
  winner. A base campaign can avert a loss, advance a last-survivor win, or simply let a third faction win first.
  Detecting an assassination against us creates an immediate survival obligation whatever route we prefer.

## Existing victory and capture problems

[digest.py](../tools/steer/digest.py) treats a boost or lead as progress and reconstructs the leader from
minimum ETA. Report actual progress and the game's decision.

## How factions form and revise their own objectives

Keep two layers. A strategic objective records a desired change over time, such as keeping a village until
tax or preventing an opponent's majority. An existing domain rule supplies a concrete next step. A truce,
trade or development may be a step toward several objectives. Only keep a separate objective when it has
its own reason to continue. Losing one sponsor must release only the work that no remaining sponsor needs.

### Generate candidates from opportunities

- **Stay viable.** Identify the next failure we can prevent, its time, and the least costly effective response.
  Include base loss, a detected assassination, a tax shortfall, supply collapse or an unsustainable deficit.
  Preserve local reactions. Avoid diverting everything toward one unsavable village.
- **Build an advantage.** When no finish is credible, use the next tax, research pick and council as planning
  horizons. Identify the bottleneck to the best feasible expansion or economic improvement. Compare solving it
  with production, a trade, a treaty, a different target or waiting. Keep expansion and recovery viable.
- **Finish or deny.** Generate a candidate for each plausible route, including close races with no coalition
  leader. Compare the next attainable scoring events, taking the earliest serious competitor on any route.
  Consider who benefits if we succeed. An intervention that hands the game to third place needs a follow-up.
- **Exploit an opening.** A visible, affordable opportunity can justify temporary pressure. Record the desired
  result and exit condition. An opponent entering Conflict by default supplies no reason to spend an army.

For every candidate keep the outcome, target, reason, latest useful start, earliest and conservative effect
time, evidence age, required assets, interruption cost and next observation. Derive latest start from the
deadline minus time to take effect, including proposal delay and travel. Unknown times remain unknown.
Do not start a negotiation after the last point when a unilateral fallback must begin.

### Select compatible work

1. Read the same faction-visible facts for every option. Evaluate legal actions against active restrictions.
   Include continuing and waiting. Reject only impossible actions. A temporary blocker gets a wake condition.
2. Compare the projected result against continuing the current course. First compare credible wins and
   preventable losses before the next deadline. Then compare durable advantage after the next event and the
   cost to obtain it. Use ranges for uncertainty. When ranges overlap, prefer reversible work or the incumbent.
   Treat a required but unconfirmed partner response as a separate scenario. Keep a viable branch without it.
3. For competing choices, compare small complete alternatives. For example, compare keeping a siege with
   signing a truce **and** sending the freed force to a timely defense. A truce scores no saved army time
   unless someone can use it. If two actions solve the same shortage, reserve only one solution. Recompute
   the remaining shortfall after each confirmed effect. Avoid an empire-wide sum of unrelated scores.
4. Admit independent work together. Use unique armies, available facilities and dated resource commitments.
   At every relevant due date, conservative stock plus reliable net income less outstanding costs must cover
   the proposed spend and minimum operating needs. Include upkeep once. Never count unconfirmed receipts.
   Expire speculative holds by their latest useful start. Recheck actual stock at each spend and reconcile
   partial results. A forecast alone cannot protect a reserve from an uncovered vanilla spender.
5. Keep useful commitments through small estimate changes. A legal status change invalidates affected actions
   immediately. For discretionary switches require better expected results after travel, lost occupation,
   treaty loss, switching time and replacement exposure. Ignore already sunk costs. Break ties by continuity,
   then stable ID. A temporary interruption resumes only if the underlying goal is still viable.

### Run this cheaply inside the game

Use the current faction tick and existing observation cadence. Start with the short list each owner already
produces, the incumbent and a fallback. Only expand a contested choice and its immediate prerequisite.
Share expensive forecasts per faction, target, horizon and observation generation. Avoid planner-wide searches
and repeated world scans for every faction pair. No provider, file polling or log event is a planning clock.

Reconcile actual orders, settlements and terminal events first. Refresh dirty observations, collect proposals
without mutating the world, choose compatible work and publish one consistent decision for this faction.
Existing owners apply the chosen actions. A synchronous treaty callback can invalidate the rest of the pass.
Mark the pair changed, recheck before further dispatch and defer expensive replanning to the next safe pass.
Use a bounded periodic review for missed events. Clear records on defeat, control change and new State.

Keep [board.py](../tools/rules/board.py) observational. Its aggregate army budget cannot prove two tasks need
the same armies. [tasks.py](../tools/rules/tasks.py) owns priority claims. Keep mission identity at dispatch
and release through the owner. Worm escape, retreat and home defense retain local authority.

## Relationships that change during play

Maintain one **directed** assessment per observer and other living faction. Skip self before diplomacy calls.
Reuse the pair storage pattern in `dmz.py`, [tension.py](../tools/rules/tension.py) for border contact and
[intel.py](../tools/rules/intel.py) for sight and aging. A faction never reads another's private plans, budget,
desired status or roleplay rules as evidence. Audit existing shared campaign readings separately.

- **Engine facts.** Team and alliance, actual diplomatic status, active treaty IDs, outstanding offers, legal
  changes, costs and earliest relevant dates. Preserve special statuses such as tribute. A truce alone gives
  no general supply immunity on the partner's land. Check the actual route and faction effects.
- **Our evidence.** Dated attacks, contested villages, observed joint action, settled transactions, treaty
  changes, visible force, threat to each win route and the likely cost of opening another front. Keep the
  last material observations with provenance. Stale sightings lose weight. A refusal may reflect inability
  to pay. Avoid a permanent grudge or a global friend/enemy scalar.
- **Our interpretation.** Show overlapping labels such as team ally, truce partner, trade partner, border
  rival, immediate attacker, victory rival or cooperating against X. Give each a reason and end condition.
  Reserve ally for an actual alliance. A roleplay instruction to favor a faction changes our choices only.
- **Our decision.** Choose the desired relationship for the next window, actions we intend to pursue or
  avoid, and what would change them. Trade and military pressure can coexist when legal. A shared enemy
  does not imply mutual trust. Keep each side's judgment independent.

On a treaty, breach, elimination, new claimant, major attack, deadline crossing or change of target, refresh
only affected pairs and commitments. An outgoing offer changes no legal status. Confirmed peace invalidates
hostile steps against that party immediately. A former partner becoming the leading threat triggers a fresh
comparison of racing, legal denial, preserving the pact or ending it. Avoid automatically canceling treaties,
retargeting all armies, or inheriting a new partner's enemies.

### Peace and conflict

A peace objective needs a beneficiary and horizon. Examples are keeping a village through the next tax,
freeing a flank before a campaign, or maintaining a research agreement until a development completes.
Compare avoided losses and usable time with lost siege progress, Influence, benefits granted to the partner
and the earliest legal reversal. Preserve the existing border, enclave and contested Annex preferences as
candidate reasons. Require a feasible next action and exit condition before initiating conflict. Re-evaluate
after a successful declaration, an expired grace period or a target changing hands. Never treat ordinary
diplomatic cancellation and betrayal as interchangeable.

Use the actual predicate and quote. Effective data lists a base 150 Influence for `ImproveRelations`, falling
with conflict duration, and two distinct 10-day grace settings. [REVERSING.md](REVERSING.md) documents
`checkDeclareWar`, forced peace eligibility and the scoped treaty event. Use `ForcePeace` only with the
actual ability and a still-useful defense. Treat `AssassinationTreaty` as a separate possible remedy.
Verify who may offer it, the price and effect. Keep local defense active until the attempt actually ends.

### Exchange and treaty economics

Distinguish a one-off exchange, a continuing agreement and a relationship change. Default to an outcome
such as “secure the remaining spice before tax,” allowing local production, spending changes or a deal.
A trade-specific request succeeds only on the specified settlement. Never assume every resource is tradable.

- Project the shortage at its due date, including committed spending and timing. Offer only surplus above
  dated obligations. Compare the cheapest timely self-supply, another partner, doing nothing and the
  proposed exchange. Value a deal by what it unlocks and what the price prevents. Check whether giving a
  rival Solari enables an earlier CHOAM finish. With incomplete information, report the risk as uncertain.
- Example with illustrative quantities. We expect to be 70 spice short after income and have 200 discretionary
  Solari. If a legal quote costs 150 and can settle in time, hold that 150 briefly. A change reducing the
  available surplus to 100 requires revaluation before commitment. A delayed or refused offer cannot be
  counted toward the tax. If already binding, account for the obligation and find another fallback.
- Evaluate continuing benefits on both sides over a credible treaty lifetime. The three standard agreements
  list 10 Authority and an upkeep trait with a 10% Authority production effect before modifiers. Compare
  research time actually saved, Solari income or timely Influence with the capture delayed by lower Authority.
  Reprice all dependent agreements when considering a truce break. Verify actual attributes, including
  [Vernius](strategy/Vernius.md) tech sharing, [Corrino](strategy/Corrino.md) movement benefits and
  [Smugglers](strategy/Smugglers.md) trade effects. Do not assume a councilor is present.
- Start with ordinary bilateral resource deals. Inspect resources, agents, treaty IDs, directions and costs
  on both sides before special acceptance. Delegate unfamiliar bundles to vanilla when permitted. A hard
  restriction with incomplete coverage must never be advertised as enforceable.

### One decision per diplomatic opportunity

An incoming offer can arrive outside the proposal pass. Keep the existing engine transaction methods. No global
truce manager should decide for both sides.

- Give a proposal a pair, objective, terms, expiry and expected relationship version. Serialize use of
  `activeTrade` per faction. Before acting, check current parties, legal terms, expiry, budget, pending
  offers and restrictions. Reuse an incoming equivalent offer where possible. Suppress duplicate pending
  offers while letting either side initiate when the other cannot pay. Respect the game's limits for humans.
- Track prepared, sent, accepted, settled, refused, expired and uncertain outcomes. Count the engine result
  and observed effect separately. For local action failure reset only our own unsent draft. After an uncertain
  side effect, reconcile before retrying. If canceling a plan cannot recall a sent offer, retain its liability.
- A changed quote must also wake a missing-resources wait. Today only Influence growth does. A stale offer
  arriving after a strategic switch gets evaluated again. Never wait for an LLM on the synchronous offer path.
- Keep one mutation per decision. In `build_peace_gate` mark the response consumed before a possibly
  mutating call. Today `done` is set after the call. Inspect the returned result and active offer. Never
  replay vanilla after a partial confirm or refusal. Keep `build_treaty_scope` narrowly responsible for which
  orders see a treaty event.

## Objective state and ownership

Keep three kinds of information separate.

- **Requested outcome.** Stable ID, source, kind, typed target or threshold, priority, optional deadline,
  expiry and pause flag. A deadline says when the result matters. Expiry ends steering authority. Use game
  seconds throughout, integer basis points for shares, and verified IDs for entities and developments.
- **Game assessment.** State, reason, current measurement, next useful action or wake condition, last material
  progress, estimated finish range and competing commitment. Keep execution phases in their current owners.
- **Work in progress.** Existing order, research queue, purchase, offer or campaign ID, its owner, contributing
  goals and next safe handoff. A local action can serve several goals. Charge its cost once.

### Lifecycle and cancellation

- Accept a valid goal even when temporarily blocked. Explain the missing condition and retry on relevant
  change or bounded review. Reject unsupported kinds, invalid targets, prohibited control and impossible
  parameters. Distinguish stale information from a known impossibility.
- Active goals can wait for a dependency, yield a contested resource or be paused explicitly. Wake yielded
  goals when the resource returns, rechecking current facts. Only an explicit resume reopens a manual pause.
  A maintenance goal can be satisfied and monitoring without consuming resources.
- Measure progress by domain, such as closing a real shortfall, arrival, occupation, completed prerequisites
  or retained base damage. Repeated selections, reservations and commands never reset the stall clock.
  On a stall release speculative holds, re-evaluate alternatives and report a reason. Wait for a meaningful
  change instead of issuing the same failed action each poll.
- End once on success, cancellation, replacement, expiry or confirmed failure. End new work for that goal
  immediately. Release only this goal's reservations. Let the existing owner finish, transfer or safely
  disengage from committed work. Report remaining effects separately. Never silently undo a purchase, cancel
  a treaty, flush vanilla's research chain or stop a shared army order. Report an unobserved outcome as unknown.

## Implementation sequence

Each step should be reviewable independently. Follow the [repository workflow](../README.md) and compare
revisions with one shipped behavior. **Steps 1–8 must work with the sidecar absent.** Keep the current v1
capture input working during migration. Do not make external protocol work a dependency of any local decision.

### 1. Observe the actual decision and its effect

The four exit-check cases (exchange, pact, refusal, forced truce) reconstruct from rows alone (LOG-CONTRACT
"Reconstruction"); `breakTreaty` and `cancelTrade` are observed. Still inferred: why a treaty ended (`dtend` with a
same-second `dwar` = the war), a treaty without a trade (a council resolution), and expiry, which AI receivers never
reach (they answer inside `proposeTrade`). Keep instrumentation out of decision inputs.

### 2. Make one local victory decision and persist its purpose

`victory.py` is the single victory response selector. Deny counters (coded, batch 6): the Governor vote (council
reads `vobj` deny; `gap` follows `cnobj`); a CHOAM leader limited by Solari gets `disrupt` (war on its villages:
buying cannot dilute it); one limited by the pool or cooldown stays `deny` with `gap pool|cd` and no action;
`CHOAMDilution` is voted yes (`dilute`) by a faction under 25% own shares and off the CHOAM route. A `deny` label
alone never triggers war. Open: no CHOAM or Governor leader has appeared in a match yet, so all of it is unjudged.

**Exit check.** Judge live `closerace` (Hegemony the only enabled route, two factions 600 apart, the first tax at
g1530): no leader, no deny or disrupt without one, `en` 1, the response naming the nearest finish; `govlead` for the
Governor route. `allowVictories` now takes any subset including Hegemony (batch 12, unrun); with every victory
blocked the reader still reads all routes on, which the boosted scenarios rely on.

### 3. Coordinate peace, conflict and coalition decisions

Every war goes through the pair decision, vanilla's order-completion war included. Offers stay exclusive by the
engine's pending-request rule, not by a gate (REVERSING "Voluntary status writers"). Coded in batch 7, unjudged: a
bought peace holds while the structure it saved is ours, a pact holds while the leader it was made against is still our target, a
war on a non-target waits under a level >= 1 victory response, and vanilla's structure defense no longer counts a
truce partner's armies as enemies (that attack broke a truce with no declaration). The plan hold has no ally or
tribute exception: neither moves strength to the leader, and a war on an ally is refused by the engine (REVERSING
"Alliance and tribute").

**Exit check.** Exercise both sides initiating a truce, a partner's unaffordable bundle, a third-party
treaty, an old offer after a leader change and an enemy becoming a partner. Record the chosen action and
forgone gain. No double response, contradictory declaration or stale offensive command. Read `diplomacy cases:`
(was each case exercised) and `plan consistency:` (verdicts at 0) of a `diplocase` or `fast` match (TESTBED "Step 3
diplomacy cases"). Ordinary matches exercise four cases except both sides actually paying; an answer after a leader
change and a receiver short at confirm need a human party, since an AI answers inside the proposal.

### 4. Prove autonomous parallel work and mid-match replanning

The research `route` request and the Annex focus (`rules/annex/focus.py`) are coded (AI-POLICY).

**First release gate.** With no external process, demonstrate the opening scenario through a truce or
refusal, a changed deadline and a continued independent activity. Compare target retention, missed
opportunities, losses and time to the next scoring event against the previous revision. Stop adding
abstractions if the decisions are unchanged.

### 5. Improve resource trades and continuing agreements

Vanilla's path is in REVERSING "Trade valuation, offers, settlement": acceptance reads weights only, offers are
shortage-blind (they read the partner's shortage, never our own, except the Spice contract guard), settlement is
instant with the sender's list escrowed for up to 2 days, and the engine has no per-pair cooldown after a trade. The
whole-stock offer is capped (AI-POLICY): a typical offer now gives half the giver's stock, none leaves it under 10%.

1. The Spice tax needs no guard: vanilla's contract guard covers sends and acceptances once the cap closed the
   whole-stock bypass (0 of 31 accepted offers left a giver short of a tax, AI-POLICY). Influence below the council
   reserve: not seen, because no faction held a reserve (`cnobj rsv` 0 in 215326 / 222507 / 225407; 52 Influence gives
   of 22-58 from stocks of 40-110). Recheck in a `govlead` match with `rsv` > 0; guard only if a give crosses it.
2. Who is funded: coded (AI-POLICY "Trade funding"): a faction responding to a leader neither sends nor accepts a
   deal giving that leader its route's resource, except against its own Spice tax shortage (`dlead`). Open: accelerate
   responses, Plascrete, a deficit exception beyond Spice.
3. Extend offer generation only for a gap that remains after the cap and the guard.
4. Continuing agreements: no change (REVERSING "treaty value"). None settles: 12 proposals in 3 logs, all by
   Harkonnen, all refused by the engine (Invalid: the sender hasn't unlocked the agreement, which vanilla's proposer
   never checks; or the 5-item limit). Net of the 10 % Authority upkeep, Trade is worth about +50 weight a day against
   vanilla's flat 300. Revisit only when a `dtrt` row shows an agreement kind; then raise `treaty.stats.tradeValue` in
   data rather than adding a valuation.

**Exit check.** A timely exchange closes a real deficit. Repeat with a late settlement, a suddenly affordable
alternative, a deal funding the leading rival and an agreement delaying an Annex. Measure prevented shortfalls,
surplus given away and delayed scoring. Deal count and acceptance rate alone cannot judge quality.

### 6. Extend survival and Hegemony decisions

Survival runs through the slot arbiter and Cell Search keeps one caster (AI-POLICY). Offer optional preparedness
only if a distinct proactive action exists.

The Hegemony finish (per-slot verdicts, enemy occupation, special-region value) and the Annex focus that follows it
(swap to a counted village, landing before the next tax first) are coded (AI-POLICY "Annex focus"). Only a leading or
accelerating faction focuses, so a runaway match shows one focus.

**Exit check.** Compare a tax-plus-capture finish with a case where occupation ends too late.

### 7. Add CHOAM, then political control

The stake, the victory bid and per-mode price ceilings are coded (AI-POLICY "CHOAM stake"); a purchase cannot
dilute a rival, so there is no deny purchase. Open: late quotes reach ~8x the opening price, so a bid is affordable
only on a stake built early; judge the ceilings and the 6-day bid horizon live.

Governor pursuit and denial (ballot, charter investment) and the Influence reserve owner are coded (AI-POLICY
"Council steering"); wars (priced by the engine's own quote) and the peaceful-Annex gate keep the reserve,
resolution actions stay vanilla (bounded, REVERSING); pursuit targets the best rival charter + 1 and holds the
Influence when the clicks don't fit. A two-candidate ballot has no `no`, so a denier backs the other candidate; the
reserve is sized to the contest and trims vanilla's ballot. Live (govlead 031317): the reserve kept every stock at
council 1, the deniers beat the leader at councils 2 and 4, and backing the other candidate seated Fremen until
LossOfRights. The deniers paid about twice the margin; batch 15c sizes each deny ballot to the margin left on the
live ballot (unchecked live). Open: Influence given in trades below the reserve (step 5), and the `govhold` tenure run.

**Exit check.** A diluted maintenance goal wakes while a completed one-shot
goal stays closed. A blocked market cannot consume the operating budget. Check a missed ballot, a faction
exception, a lost charter, a LossOfRights yes at the next council, and the case where the Governor charter is on that agenda instead.

### 8. Decouple campaigns from the global leader

Each faction has a campaign target with enemy faction, exact base ID and generation, and
[bkcamp](../tools/rules/bkcamp/__init__.py), Annex footholds, base-kill casts and raze retreat holds read the
bound base. Verify eligibility, war, home coverage, travel and recovery. The kill time is measured (AI-POLICY): no
base died in 3 campaigns (best 15k of 40k hp); the base is hit 1-11% of a go period at 12-24 hp/s, so a fresh
intervene no longer passes. Measured on `175800`: a go is 44% ring wait (the 10-day timeout; the ring never fills,
armies stand 310-450 out), 19% hit, the rest travel, gaps and tail; a go ends with the whole wave lost for 1-11% of
base hp or at the 25-day cap; a member is out of war after the leader's peace 29% of the span; the base heals 5%/day
with +10 armor only in the `SpacingGuildRessources` resolution window. Coded: arrival-based commit, out-of-war members
kept home, no strike in the regen window, and (batch 8, unjudged) re-arm in place after a lost wave. First `killplan`
run (`004150`): three members on one base, a 140 s strike for 24% of its life, then the wave bled out in fights and
resupply (`skip busy`) 100-800 out from the base and was lost; the plan then dropped to level 1, because the testbed
holds the leader 5-7 days from a blocked win against a 21-day kill. With kill days / 200 the second run (`013103`)
held level 2 for 45 days and re-armed, but took only 9%: the go started on power the muster could not take
(unclaimed armies in the 0.5-0.9 band went on vanilla heal trips); batch 10 counts them out and musters at the
campaign's own refill floor; the go clock runs from the latest member dispatch (batch 11). Run `022227` struck not
at all: armies mustered at half supply fell under it crossing enemy land and were pulled mid-march; batch 14 projects
arrival supply at dispatch and keeps a dispatched army in the wave. Open: a Supply Drop at staging for far members,
and whether repeated waves can outpace 5%/day healing at all.

**Exit check.** Two factions choose different bases without sharing strength or redirecting each other. Swap
during muster and after dispatch. Confirm safe release and continued local defense.

### 9. Add optional roleplay restrictions, then external editing

Implement the local constraints below for one narrow, auditable action first. Demonstrate a complete match
with a locally defined role and no provider. First action (being built): `forbidDeclaration` A -> B until a game
time, from the scenario key `roleplay` bound into the boot (owner `rules/roleplay.py`). War declarations have two
writers, both in `rules/pairs.py` (the pair decision and the order-completion war); treason by armies is already
blocked for every Peace partner (`dtru`), sieges cannot land on a partner, our operations are `areAtWar`-gated, and
vanilla's one hostile operation that can pick a Peace partner (Marauders Raid) is refused for an actor holding a ban. Row `rpblk` records each blocked choice; the
live check reports violations, blocked choices and expiry. The same choice is exposed to the sidecar (batch 15,
unchecked: runtime table, goals-file v2 `rules`, steer op `rules`); open: its live run and a real-provider run. A disabled or empty
adviser should leave the autonomous decisions unchanged. Recheck all writers when expanding a restriction.

Migrate `tools/steer/{model,providers,digest,events,guards,sidecar}.py` together. Show capabilities, active and
waiting objectives, source, blockers, commitments, next opportunities, visible deadlines and available edits.
Preserve IDs and revision when trimming the digest. Derive offered targets from the faction's own legal options.
Keep `EventQueue` for coalescing calls. Wake on a material change, terminal result or review deadline.

Apply progress protection, dwell and reversal checks to the affected goal or competing choice. Keep a global
call budget and count changed goals so one batch cannot evade edit limits. Allow deliberate cancellation with
freshness and ownership checks. A progressing capture cannot suppress an unrelated research edit. Use the same
menu for scripted, random and model providers. Never let the model define its own success test.

**Exit check.** Exercise add, pause, priority swap, failed replacement, target loss and cancellation while
another goal progresses. Force the preferred trading partner to become a victory threat. Compare soft loyalty
with a hard prohibition. Check an attempted restriction bypass through vanilla, a stale reply after human
intervention, a disappearing provider, expiry and reload. Record blocked choices and their opportunity costs.

## Optional roleplay and adviser controls

Use one typed policy for a local scenario, a human or an authorized LLM. A normal match starts unrestricted.
A roleplay faction can intentionally sacrifice win probability. Keep roleplay adherence separate from
competitive evaluation. Do not fork the AI or create a separate roleplay command path.

- **Preference** influences comparable choices. “Favor trade with Vernius” can yield if it would finance
  their victory. It does not assert a pact or give Vernius information.
- **Objective** asks for a measurable result. “Secure a truce with Fremen by the next tax” is blocked if the
  grace period runs too long. “Remain at peace through tax” is measured over the interval. Report an external
  breach separately from a voluntary one. “Contain Corrino” needs a concrete outcome such as preventing a
  named capture by the deadline. The local AI chooses the method.
- **Hard restriction** removes a precisely scoped action, even if a better win is lost. For example, forbid
  voluntary declarations against Fremen, or forbid initiation and acceptance of resource exchanges with
  Corrino for a fixed time. The former still permits defense if attacked. The latter does not automatically
  forbid a pure truce. Define any defensive exception explicitly. A broader ban on initiating hostilities
  also needs raids, offensive operations, indirect treaty breaks and relevant vanilla paths covered.

Use game legality and control ownership first. Intersect the player's restrictions with delegated restrictions,
then evaluate local survival and victory within the remaining actions. Apply soft preferences last. A model
may add, replace and retract its own directives only within an explicitly delegated faction and action scope.
It cannot relax a player restriction, edit another faction or directly delete an autonomous obligation.
To prevent an autonomous choice from immediately returning, request an explicit scoped exclusion with an end
condition. Merely canceling a requested goal withdraws its extra motivation.

Validate the complete resulting policy at admission. Reject contradictory mandatory directives, unsupported
scope or an invalid swap as a unit. If a legal objective later becomes unreachable, report which rule blocks it
and continue the best permitted alternative. Never silently waive a hard ban to win. Check constraints during
selection and again at the actual action, including incoming offers, vanilla callbacks, automatic retries and
in-flight work. Explicitly list unavoidable prior effects. Do not promise to undo an already binding agreement.
Advertise a hard restriction only after every relevant writer can enforce it. Otherwise offer a preference.

A roleplay policy takes effect once the game accepts it. It persists to its stated expiry even if the model goes
offline. Support edits mid-match. On expiry recompute from current facts without resuming obsolete orders.
Apply a fresh session policy on load only from an explicitly configured local profile or new session-bound edit.
Never silently carry live target IDs into a new State. If a profile must apply from the opening tick, bind it
before the first autonomous decision. A delayed file cannot provide that guarantee.

### One optional editable block

The following is an illustrative provider request for a future build. The provider receives only current,
faction-visible options, objective IDs and statuses. The sidecar binds the response to the session, faction,
observation time and accepted revision that produced the menu. It assigns new IDs and validates absolute game times.

```json
{
  "baseRevision": 17,
  "changes": [
    {"op": "replace", "id": 4, "with": {"kind": "pursueVictory", "route": "hegemony"}},
    {"op": "add", "goal": {"kind": "seekTruce", "faction": "Fremen", "byGameS": 3600}},
    {"op": "add", "rule": {"kind": "forbidDeclaration", "faction": "Fremen", "untilGameS": 4200}},
    {"op": "cancel", "id": 9},
    {"op": "add", "goal": {"kind": "research", "development": "GridexPlane", "priority": "normal"}}
  ]
}
```

An empty change list keeps everything. Omitted IDs are untouched. A replacement retires one goal and creates
a new identity in the same transaction. Change priority, deadline, pause or resume in place. Use replacement
when the meaning or target changes. A swap of priorities is two updates in one transaction. Manual objectives have
their own ownership. Only delegated directives are editable. A route preference can be time-limited.
Canceling that preference returns the choice to the faction. Changes to live relations during the call
require a fresh assessment. The example assumes a delegated faction other than Fremen and a verified
development option. Set the observation time and permissions outside the model.

Start with a fixed small bound, provisionally four external goals per faction. Keep survival obligations outside
that bound. Allow one preferred victory route. Reject mutually inconsistent requests with a reason. Multiple
compatible goals for a scarce facility can wait for its next decision. Keep prerequisite chains local to each
domain. A general dependency language, planner search tree and second command scheduler add no value yet.

### Delivery and recovery

Extend [goalspec.py](../tools/goalspec.py), [goalfeed.py](../tools/goalfeed.py) and the existing game reader.
The file contains the latest update per faction. Polls can skip writes, so publish the complete desired set
of external goals and rules for one faction. Local plans stay in the game. Never rely on delivering a sequence of individual edits.

1. The sidecar applies a validated batch to the last acknowledged external set. All live writers use the same
   lock and check the expected revision inside it. Permit one outstanding snapshot per faction initially.
   Keep the acknowledged set separate from a pending publication. A rejected snapshot cannot become the
   starting point of the next edit. A delayed reply cannot silently rebase itself onto a manual change.
2. A v2 snapshot carries `match`, `faction`, `revision`, `baseRevision`, `observedGameS` and bounded `goals` and `rules` lists.
   Require the current session, a fresh observation including for cancel, no future timestamp, a new revision
   and the game's accepted base revision. Check AI control and vanilla exclusions at intake and use.
   Validate all changed entries before one set replacement. An invalid replacement leaves the original intact.
   Recheck feasibility at dispatch. Never try to roll back game actions as part of file acceptance.
3. Keep runtime state by session, faction and directive ID. Preserve unchanged records across publications, including
   elapsed Authority waits. A goal finishing during provider latency stays terminal even if echoed unchanged.
   Reject edits to finished IDs. Keep terminal status until acknowledged omission, then retire it. Use increasing
   new IDs and a high-water mark to prevent reuse. Reject the same revision with changed content. Idempotent
   retries return the original decision without new actions or budget charge.
4. Report accepted revision separately from per-goal execution. Emit bounded status snapshots periodically
   and on request-relevant transitions, including current session, last decision, active IDs and outcomes.
   After missed acknowledgments or a writer crash, reconcile from the game before proposing another edit.
   Repair an interrupted state-file/output-file pair by republishing the identical pending snapshot if needed.
   If reconciliation is impossible, stop external edits and let local play continue. A load gets a new
   `gsess`. Never replay old goals into it. Pause uses game time. Human takeover releases steering.
5. Keep v1 set/clear compatible for a single legacy capture. Once v2 owns a faction in that session, reject
   raw v1 overwrites and translate legacy CLI commands to edits of the designated capture only. Keep malformed
   replay inputs isolated from live publishing. Budget the whole UTF-8 file across factions before replacing
   either file. Today's 4,096-byte file limit is shared. Measure worst case and bound both reader and writer
   together. The provider digest has a separate 4,096-byte limit.

## Decide whether it actually helps

For each step check the affected contracts, both boot targets, human and vanilla exclusions, bounded memory,
log cost and runtime. Reuse the current goal, stale-response, steering, research and campaign checks. Record
unexercised cases as inconclusive. Keep [progress.md](../progress.md) for measurements and update
[AI-POLICY.md](AI-POLICY.md) and [TESTBED.md](TESTBED.md) as behavior ships.

Compare the previous revision against new autonomous play first. Then compare new autonomous, scripted,
random and LLM steering on matched factions, maps, seats, difficulty and horizons across repeats. Scripted
steering isolates execution quality. Random edits expose gains from merely changing targets. Replay can
check delivery and decisions but cannot simulate the outcome of an alternative action.

Track useful truces, protected scoring windows, avoidable treaty losses, trades settling before the need,
failed re-entry after peace and changes of allegiance that arrived too late. Measure missed opportunities
alongside actions taken. Separate competitive outcomes from adherence to deliberately restrictive roles.

Use normal resources and enabled victories for actual wins, route, time to finish and losses. The documented
[benchmark](TESTBED.md#benchmark-normal-resource-and-late-game-several-seeds-rotated-seating-baseline-vs-experimental) disables Hegemony, political and economic victory. Its inferred survivor
metric cannot establish those wins. Use focused scenarios for deadline accuracy, lost home territory, failed
taxes, wasted spending, stalled time, canceled work and parallel progress. Record opportunities as well as
successes. A better steering interface is useful on its own. Claim stronger play only when comparable match
outcomes support it.

## Evidence and design references

Use [baseline.json](../baseline.json) build 26892463, game 2.2.8.33028, for mechanics. The local `work/data.effective.cdb` inspected here is
generated. Recheck the installed pack, effective attributes and actual engine path before relying on any
value. Where a wiki-derived note conflicts with the effective data or the actual engine, flag it for
verification. Never carry an old patch's numbers into a live decision. Data describes available rules. It does not prove that the AI calls them. The incident archive
is `work/logs/20261216-190930-999193c1-d408c0653c.log`, identified in [progress.md](../progress.md) as a
boosted run on an earlier revision. It is an incident to reproduce. No internet guide supplies game constants.

The following references inform architecture only. Their results do not establish better play in this mod.

- Jeff Orkin, [Agent Architecture Considerations for Real-Time Planning in Games](https://ojs.aaai.org/index.php/AIIDE/article/download/18724/18501).
  Reconsider goals after meaningful changes and cache expensive observations.
- Kevin Dill, [Structural Architecture, Tricks of the Trade](https://www.gameaipro.com/papers/structural-architecture-tricks-of-the-trade.html).
  Distinguish temporary interruption from abandoning a choice. Preserve useful commitments through noise.
- Google DeepMind, [AI for the board game Diplomacy](https://deepmind.google/blog/ai-for-the-board-game-diplomacy/).
  Treat unconfirmed partner behavior as uncertain. Keep a fallback when a plan relies on voluntary cooperation.
