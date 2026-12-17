# Autonomous diplomacy and optional LLM steering

Design and implementation order • 17 December 2026 • Baseline `1b0fb5b`

**The game must play a complete match with no adviser.** Each faction identifies needs, proposes and answers offers, pursues treaties, funds votes, changes sides and tries to win using its own observations. The optional adviser can change priorities, exclude a strategy or request a particular legal action. The same game code checks, executes and verifies every decision. Never wait for the model on the game thread.

Build the first useful feature without touching the model. A faction short of Spice before its payment should discover the shortage, compare trading with production and stockpiling, buy only what it needs from a suitable partner, protect its next ballot and verify whether it paid on time. Then give the adviser access to that same capability.

## What exists today

- [Goal transport](../tools/goalspec.py) supports a village capture goal (`set/clear`) and a separate v2 adviser rule list (`rules`). The sole restriction is `forbidDeclaration` against a faction. It covers voluntary declarations. It cannot guarantee peace, friendship or an end to hostilities.
- [The sidecar](../tools/steer/sidecar.py) already builds a faction digest, queues events, calls a provider, catches up on the live log, checks freshness and budgets, publishes through [goalfeed](../tools/goalfeed.py) and tracks acknowledgments. It has none, random, scripted and Claude providers. The scripted plan currently exercises rules. A replay uses synthetic acknowledgments. It cannot prove the game acted or that a model improves play.
- [The game reader](../tools/rules/goals.py) accepts revisions by faction and slot, with a shared revision counter per faction. It currently polls every five game seconds and skips files larger than 4,096 bytes. The sidecar digest and the update file have separate limits. No current operation can order an exchange, select a ballot or switch off an arbitrary strategy.
- [Pair decisions](../tools/rules/pairs.py) already arbitrate declarations and peace proposals. [Peace handling](../tools/rules/peace.py) checks coalition pacts and siege exposure. [Council decisions](../tools/rules/council.py) already invest, reserve Influence and steer selected ballots. Extend those owners.
- Vanilla `Trading.regularUpdate` still initiates ordinary deals through saving, intention and dump checks. `requestTrade` reduces a delay. It cannot specify terms. [offercap](../tools/rules/offercap.py) corrected a quantity error. Vanilla's relative weights and limited guards still dominate ordinary acceptance. They omit the marginal value of reaching a deadline, lost opportunities and which opponent benefits.

### Evidence from ten verified archives

In the ten 17 December files from 090152 through 125641, counting usable `dsend` rows through the first `win` row or file end, 34 of 456 attempts contained at least one Research, Trade or Political Agreement. Twelve returned `TradeMaxItems`, thirteen `Invalid` and nine succeeded. All nine matched successful confirmations by sender, receiver and offer time. Four files contained traps. This is diagnostic evidence across builds and scenarios, not a balance benchmark.

In `20261217-094555-c2e1c114-27d763ab71.log`, lines 106559 and 106601, Fremen exchanged Intel and Spice for Solari, Plascrete and Influence with Smugglers alongside Research and Trade Agreements. This fit because the engine checks **five slots per side**. The sender used four and the receiver five. All twelve item-limit failures exceeded five on at least one side. All thirteen invalid bundles fit. Cause (code reading and log elimination, [REVERSING](REVERSING.md)): the sender had not unlocked an agreement in the bundle, the only `Invalid` the vanilla proposer can reach; 8 of the 13 are Harkonnen, which never sent an agreement successfully. The `dchk` row confirms it live.

## 1. Describe actual trade terms

Use the effective game's `treaty`, `trait`, `development`, `resource` and `constant` sheets for discovery. Use the live engine for legal terms, costs, unlocks, relationship, limits, target, quantities and cooldowns. [Engine notes](REVERSING.md#diplomacy-transactions) document proposal and settlement. Data entries alone cannot establish availability in a particular match.

- **Resources.** Recent offers contained Spice, Solari, Plascrete, Intel and Influence. Ask the live tradability checks for each direction. Authority is a treaty and expansion cost here. Do not expose it as a transferable currency. A resource with a trade weight is not necessarily exchangeable.
- **Research Agreement** (`ResearchAgreement`). The data gives +2 Knowledge and describes faster research on developments the other party already knows. Estimate which prerequisite finishes sooner and who profits more. Use only visible partner knowledge or a range. Verify the actual rate change.
- **Trade Agreement** (`TradeAgreement`). The data gives +3 Solari production per village and +3% Solari production. Estimate realized net income for both parties. A wealthier partner may turn the same deal into the winning CHOAM purchase first.
- **Political Agreement** (`PoliticalAgreement`). The data gives +2 Influence production and a 0.8 treaty upkeep multiplier. Compare available votes at the next council, war costs and cumulative Authority upkeep. It promises no particular vote.
- All three carry the same vanilla weight of 300 and list a 10 Authority proposal cost. Both sides receive an upkeep trait with a base 10% Authority production term. Read actual modified costs on each side. Compute the lost annex window, time to repay and risk of early termination. Recheck whether the proposer has unlocked the treaty. The generic unlock sources are Lay of the Land, Advanced Engineering and Diplomatic Maneuvers respectively. Resolve faction replacements by `Unlock_TTreaty` effects. A locked agreement can justify a research request only when its likely useful lifetime repays the delay to competing developments.
- **Non-aggression Pact** (`ImproveRelations`) buys time, can end an active siege and constrains subsequent war. Price the territory saved or surrendered and who can exploit the interval. Keep `ForcePeace` separate from voluntary agreement. Count one bilateral pact even when both term lists contain it.
- **Special cases.** Captured agents can be returned to their owner. Revalidate identity, owner, capturer and assignment at confirmation. Treat Guarantee of Safety (`AssassinationTreaty`), Tributary (`MilitaryPressure`), Corrino's Imperial Mandate and Vernius's Harmless Gadget as distinct capabilities. Only enable each after verifying its direction, effects, refusal consequences and legal combinations. Keep test, hidden and conquest-only entries out of ordinary skirmish menus.

Resource delivery and treaty effects are engine transactions. A promise to vote, attack later, spare a village or avoid buying shares has no verified binding term here. Do not bundle such a promise into an apparent guaranteed exchange. Without a real communication path the AI can infer incentives and observe actions. It cannot assume anyone received a private bargain.

## 2. Make ordinary trading purposeful

### A. Identify the problem before choosing the partner

Built for the Spice tax ([trade](../tools/rules/trade.py), unrun): an expiring `tneed` record within 270 s of the tax, conservative and credible harvest cases, escrow counted once, a `wait` decision as the no-deal plan. Left: the other owners below, and no-deal alternatives beyond harvesting (sell, delay, raid). Have the existing owner publish a small, expiring need when circumstances change. Store the resource or effect, minimum useful amount, useful upper bound, deadline, consequence of failure, alternatives and owner. Include opportunities to sell a surplus before a cap or buy a useful treaty even without a crisis.

- Contracts supply the next spice obligation and credible harvest before it. Account for raids, current stockpiling, sales and payments already made.
- Council and pair decisions supply Influence needed for plausible ballots, charter investments, declarations or peace. Consider the same funds once. A reserve is released when its objective expires or becomes impossible.
- Expansion supplies the Authority cost of the next reachable capture. Construction supplies the missing input for a useful completion. Research supplies the deadline for a capability. CHOAM and espionage supply dated purchases, upkeep and defense needs.
- Survival and the current victory race can change the priority of a need. If the AI cannot meet every obligation, compare the consequences and record what it deliberately gives up. Avoid permanently reserving every possible future expense.

For each payment date project stock after confirmed inflows, credible production, unavoidable payments and prior commitments. Keep a conservative case for uncertain income. Exclude unaccepted receipts. The sender's escrow has already left stock. Never subtract it twice. Compare the projected shortfall with a no-deal plan that may change production, sell, delay, raid or abandon the objective.

### B. Generate a small set of useful offers

Built for the Spice gap: all rivals except at-war pairs and the leader, a simple exchange sized to the gap, the give with the lowest opportunity cost, a bounded concession, acceptance estimated apart from value (vanilla's weight rule, discounted by refusals), no repeat to a pair inside the retry window. Left: treaty and multi-resource offers, gifts, human acceptance.

1. On a changed need, a partner opening, a refusal worth revisiting or a due review, consider all three rivals. Skip illegal pairs. Separate public facts, own observations, explicit offers and guesses. Do not use another mod AI's private goals, budget or hand as a source of bargaining power.
2. Try a simple exchange sized to close the gap. Offer the resource with the lowest opportunity cost here and plausible value there. Consider a second resource or an agreement only if it improves the result. Try treaty-only and wait alternatives. Permit a gift when legal and strategically justified, such as enabling a distant defender to delay a leader.
3. Bound the maximum concession by the cost of the best alternative. Validate actual units, tradability, side-specific limits, signed treaty costs, active agreements and available agent identities. A failed large bundle is a construction problem. Try a smaller independently useful deal. Do not split an indivisible exchange into unsecured installments.
4. Score the **change to our position if accepted** against the best feasible alternative. Include the immediate unlock, remaining value over the likely treaty life, what we give up, the rival's newly enabled actions and third-party effects. Compare acceptance probability, time lost on refusal, locked resources and remaining opportunities. Use low and high estimates for uncertain effects. Avoid adding unrelated raw units or counting the same benefit as income, purchase and victory progress three times.
5. Estimate acceptance separately from value. For vanilla, use observed weights and checks as a prior. For humans or mod players, update from comparable offers, terms, urgency and relationship. A local validation failure reveals nothing about willingness. An expired request is weak evidence. Prevent repeated near-identical offers, reciprocal loops and retries that monopolize a recipient.

**Worked example.** Suppose 80 Spice is missing after projected harvesting. A offers it for Influence needed to deny Governor. B asks for surplus Plascrete. C would accept Solari but is near an attainable CHOAM majority. Compare the likely ballot, delayed construction and whether C can actually buy enough shares in time. If B's Plascrete would finish the only airfield that can save the capital, recompute. The review should explain which deadline or opportunity changed the choice. Never encode a permanent partner ranking.

### C. Answer incoming requests using the same reasoning

Built for mod factions: the exact bundle is judged with roles reversed; a deal that deepens our Spice gap near the tax or takes Influence below the council reserve is refused through the engine, the rest goes to vanilla. Evaluate the exact bundle with roles reversed and current stock. Check the recipient's deadlines, defense, treaty upkeep, escrow, policy and the opponent's likely use. A generous deal can finance the winner. A costly deal can avert immediate elimination. Preserve protections for a winning siege and distinguish a plain truce from a bundle. (Built: the coalition shortcut drops a partner no longer publicly at war with the leader; a pure Guarantee of Safety and any offer during a siege on our structure go to vanilla.)

If a different bundle works, refuse the original through the engine and consider a fresh proposal after the pair becomes eligible. Keep the two offer IDs linked for analysis. Do not edit the other party's request or assume a native counteroffer. Let the recipient decide independently, even when both sides use the mod.

### D. Execute once and account for the result

Built (unrun): one executor `aimod_texec` (busy mark before the engine, argument and tradability checks, locked treaties refused, item slots counted after construction, weight check, one send, reset only its own unsent draft, `tsend` per attempt joined to `dsend` by `ot`). Left: migrating vanilla's initiation for mod factions (the last bullet). Add pure candidate generation and evaluation in `tools/rules/trade.py`. Use the pair dispatcher for outbound arbitration and one common executor for terms. Reuse the engine's `checkStartTrade`, `startTrade`, `addResource`, `addTreaty` and `sendTrade` path. Never write stocks, relations or votes directly.

- Do not build hypothetical offers in `activeTrade`. The current `startTrade` replaces that object. Build only the selected proposal after rechecking AI control, draft ownership, policy, budget, freshness and pair state. Check the engine-expanded terms because it can add a pact or mirror an agreement. Use `HTrade.getItemCount` per side (resource entries + treaty entries + one if the agent list is nonempty). Reject duplicates, nonfinite amounts and wrong direction before construction. Reset only a draft that this executor owns on an unsent failure.
- Serialize use of the faction's trade manager. Mark the attempt in progress **before** calling the engine. A reply can arrive inside the send, before its log row. Check cross-pair commitments again after any callback. Avoid simultaneous declaration, truce and resource drafts for the same pair.
- Migrate the ordinary vanilla initiation and response paths to the same decision owners for mod factions. Inspect all three vanilla trade checks, pair proposals, forced actions, incoming alerts and order-triggered declarations. Keep vanilla-controlled factions on their own path. Never allow a second sender to race the first, or replay a partially executed transaction after an exception.
- Join `dsend/dans` by session, directed pair and `ot` with local attempt identity. Match terms and treaty changes, flag collisions, and reconcile actual balances. Confirmation success establishes settlement. Distinguish local failure, pending, refused, expired, failed confirmation, cancelled and unknown. Verify refunds separately, especially cancellation. Silence is never permission to resend.

## 3. Connect trade, politics and changing loyalties

The council owner already reads eligibility, agenda readiness, candidates, spendable votes, locked ballots, Minor Houses and charter tenure every 30 s. Left: a per-council assessment of what each outcome changes, and letting the owner compare investing, voting, saving Influence and pursuing a competing resolution. Preserve legal fallback choices if a preferred candidate disappears.

Track each partner's **specific expected action**. A truce closes one front. It gives no assurance of a shared ballot, joint attack or durable loyalty. In Diplomatic Congresses, compute support per candidate. Two opponents of the leader can split their votes. Compare votes already locked, plausible support and a case where an apparent ally abstains or supports a rival. Use observed conduct and public incentives. Built: truce offers, the council reserve, the deny ballot and the pact record read public wars only; an apparent ally that voted elsewhere is recorded (`cncd`) and leaves plausible support. Left: partner `bkv` / campaign reads in `bkcamp/numbers.py` and `opsbrain/{agents,buying,casting}.py`.

A trailing faction can still control the outcome. It might be preserving a comeback, retaliating for a betrayal, extracting payment or choosing whom to help. Keep these explanations provisional. Consider whether a deal exposes us to a switch, whether we can recover without a partner, and whether a previous betrayal cost us a decisive vote. Keep trying to win unless an explicit roleplay policy narrows our options.

**Reviewed: 094555.** Harkonnen (pursuing Governor) sold 750 Influence to Atreides (denying) at g836 by vanilla judgement with a 0.7% weight margin; no council reserve entered either answer. The deniers size their ballots to the leader's bound + 1, so the 922–921 margin is an artifact of that sizing; the sale cheapened the denial of Harkonnen's own bid by about 750 votes, but the log does not show it decided the result. Lesson for the trade owner: an incoming bundle that asks for Influence must be judged against our own council objective.

## 4. Give the LLM a narrow, reliable interface

Built (transport, unseen live): v3 `op request` in [goalspec](../tools/goalspec.py) (`CAPABILITIES` names every supported and unsupported operation with its reason), the one-shot publisher in [goalfeed](../tools/goalfeed.py) (own slot, queue, oversize refusal, restore on failed replace), game admission in [goals](../tools/rules/goals.py) (match, observed age, expiry, exact base revision, request-id idempotency, one in flight, `gcap` / `greq` rows, `request_take` / `request_report` for owners), the sidecar request book, menu and digest blocks; v1/v2 clients unchanged; `probe` is the only executed kind. Left: `proposeTrade` / `allocateBallot` executors (the owners register in `helpers['request_executors']`), menu sources from quote and ballot rows, wake events for deadlines and newly legal partners. Supported restrictions stay `forbidDeclaration` only: no-gifts, Intel transfer, assassination and the three economic-victory scopes have writers without a veto (`choam._stake_buy` and vanilla `checkCHOAMShares`, `victory.py`).

1. **Preference** — favor a partner, research line, resolution or victory route when competitive. The local AI may decline and explains why. No obligation to force the preference.
2. **Objective** — acquire at least 80 Spice before a deadline, reach a truce by a date, remain at peace for an interval, or deny a Governor bid. The owner chooses the method. Distinguish a result achieved independently from an action caused by the adviser.
3. **Restriction** — exclude a specific voluntary action or strategy within a delegated scope and duration. Example scopes include no outgoing resource gifts to C, no accepting deals that transfer Intel to C, no voluntary assassination starts, or no active pursuit of an economic finish. Define whether passive holdings, defensive action and existing commitments are affected. If any relevant writer can bypass a restriction, report it as unsupported.
4. **Exact request** — propose a specified bundle once or cast a specified legal ballot within a cap. A valid delegated request takes precedence over ordinary preferences. The game must either execute those terms or explain the blocker. An offer cannot guarantee acceptance. A vote cannot guarantee a result.

For example, “avoid economic victory” needs clarification in the interface. Offer three distinct scopes. A preference devalues that route. A strategy exclusion removes it from our own finish choices and route-driven spending while retaining threat detection and permitted defensive buys. A purchase ban must also cover vanilla buys, blocking purchases and every other voluntary acquisition it claims to forbid. None guarantees that a passive event cannot trigger victory. When a restriction expires, recompute from the current race instead of resuming an old plan.

### What the adviser sees

Built: `ops`, `req` and `focus` digest blocks and request events; trimming withholds the menu last. Left: the views below for real offers and ballots. Show the acting faction's objective, visible rivals, time remaining, available budget after commitments, uncertainty, applicable restrictions, pending actions and a short list of feasible options including waiting. For an offer include both directions, costs, expiry, predicted consequence and nearest competing use. For a ballot include council ID, phase, legal choices, free and paid votes, committed votes and maximum additional spend.

Wake on a material opportunity, critical deadline, newly legal partner, changed agenda or failed dependency. Coalesce changes. Never block an incoming answer or a council deadline waiting for the sidecar. Omit stale or hidden information. When the digest cannot fit, trim optional history first and withhold actions whose essential context is missing. Keep provider text out of executable fields.

### Proposed exact offer contract

Example of a future v3 update after the publisher has attached the session, faction and revision. The numbers are illustrative. This is not valid input to the current game.

```json
{
  "v": 3, "match": "example-session", "faction": "Fremen",
  "revision": 42, "baseRevision": 38, "op": "request",
  "requestId": "trade-17", "observedGameS": 1100, "expiresGameS": 1160,
  "action": {
    "kind": "proposeTrade", "to": "Smugglers", "style": "Normal",
    "give": [{"res": "Plascrete", "qty": 200}],
    "ask": [{"res": "Spice", "qty": 80}],
    "treaties": [], "quoteId": "q12", "maxAttempts": 1
  }
}
```

Resolve a short-lived quote against the game's current facts. A provider can choose an existing quote or request a quote for custom terms inside delegated limits. Quoting must not send anything. Bind the quote to faction, counterparty, complete terms, maximum costs, policy revision and deadline. Return the expanded bilateral terms. Reject an added pact, changed quantity, substituted partner, excess fee or forced style unless that exact effect was approved. If the player wants bargaining, use an objective with explicit limits instead.

For a ballot bind council, resolution, choice, requested **final** allocation, maximum total Influence cost, whether other ballots may change and phase expiry. Compute the delta from the live ballot. Never add the same votes twice. A closed vote or changed candidate returns a precise failure. Review the engine's final ballot and the result separately.

### Reliability rules

Built in the v3 transport: authority stays with the game (advertise only `gcap` kinds, revalidate AI control at take), one-shot requests in their own slot apart from desired state, freshness (session token, observed age, future expiry, exact base revision), idempotency (same id + same content = `duplicate`, changed content rejected, intent recorded before the engine call, ambiguous = `unknown`, never resent, a new session voids requests), staged feedback (`greq`: admitted, attempt, sent, settled / refused / failed / blocked / expired / unknown, effect; late stages reconciled) and expiry that never undoes sent work. Each executor still revalidates policy, counterpart, funding, quote and ballot phase against the live game.

### What reliable steering means in a report

For an illustrative request `trade-17`, report “admitted at g1105, sent unchanged at g1106, refused at g1110, shortage still 80, local planner seeking another source.” The exact request succeeded at delivery. The underlying need remains open. Never retry that request automatically. If instead the quote became stale before sending, report zero sends and the changed precondition.

Track eligible requests, admissions, actual attempts, exact matches to authorized terms, confirmed outcomes, late replies, duplicate effects and unresolved results separately. For restrictions, report exposed opportunities, blocked actions, bypasses and outcomes imposed by opponents. For preferences, compare otherwise eligible decisions with and without the preference using the same recorded inputs offline. A change in ranking shows influence. Only live comparisons can show stronger play.

## 5. Delivery and proof

1. **Observe first.** Built: `dchk` (item counts, unlock and tradable masks, draft ownership after each treaty send) and [tradeledger](../tools/tradeledger.py) (one attempt per `dsend`, class, failed check, term match, flags, snap reconciliation; the replay reproduces 456 / 34 / 12 / 13 / 9). Left: one live run with agreements (`tradeledger <log> --attempts`: `invalid_by_check` should be `treaty_not_unlocked`); a tolerance-free settlement proof (snaps lack Intel, Authority and treaty costs); baseline analysis by revision.
2. **First autonomous release.** Built, unrun (scenarios `spiceshort` / `spicenone`): the Spice shortfall example and ordinary incoming valuation through a shared execution path. Run without a sidecar, goals file, provider or external reader. Measure shortfalls covered before tax, failed taxes, concessions, escrow time, rival progress and displaced votes. Include a case where declining to trade was sensible.
3. **Generalize locally.** Add competing resource needs and the three economic, research and political agreements. Then integrate truce, coalition and ballot forecasts, agent returns and special terms one verified capability at a time. Exercise a partner switching sides, a mixed bundle, a disappearing agent and a rival benefiting from a deal. Preserve human and vanilla control boundaries.
4. **Exercise the interface with scripts.** Built: v3 in the publisher, hook, guards, provider schema and ledger, scripted `probe` requests. Left live: Test exact offers, objective expiry, restrictions and ballot allocation. Inject stale responses, reordered callbacks, duplicate IDs, file replacement, human takeover, provider outage and reload. A failed replacement leaves prior accepted state intact. Prove a blocked request neither spent resources nor prevented unrelated local activity.
5. **Evaluate optional steering.** Compare no sidecar, observing only, scripted, bounded random and model advice under matched seeds, rotations and fixed opponent mixes. Use normal starts and enabled victories as in [strategy feedback](STRATEGY-FEEDBACK.md). Separate directive delivery, compliance, effectiveness, win outcomes and cost. Keep provider timeouts and missed deadlines in the results. Simulated acknowledgments establish parsing and scheduling only.

Offline checks protect conservation, authorized scope, one execution per request, correct attribution, expiry and recovery. Keep choice of partner, price, treaty, vote, victory route and whether to betray open to improvement. A policy that trades less but wins more can be the better trader.
