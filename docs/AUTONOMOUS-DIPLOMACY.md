# Autonomous diplomacy and optional LLM steering: remaining work

Built pieces live in code (see [README](../README.md#where-built-designs-live-their-plan-docs-are-deleted-git-history-has-them) and [AI-POLICY](AI-POLICY.md)): shared trade executor `aimod_texec` with vanilla `doTrade` disabled for mod factions (`rules/trade.py`, `rules/tradegoods.py`), Spice tax and goods needs (`tneed`/`tquote`/`tlink`), incoming Spice/Influence valuation, council observation and Diplomatic Congresses (`rules/council.py`, `rules/cgwar.py`), v3 request transport with `allocateBallot` (`rules/ballotreq.py`, `steer/menus.py`) and `proposeTrade` (`aimod_treq`, `steer/sidecar.py QuoteMenu`), `forbidDeclaration`, and `dchk` / [tradeledger.py](../tools/tradeledger.py). Open live checks are tracked in [progress.md](../progress.md).

Principle: every faction must play a complete match autonomously with no adviser, sidecar, goals file, or log reader; the adviser only narrows priorities or requests legal actions through the same game executors and never blocks the game thread.

## 1. Unbuilt trade valuation and terms

- **Agreement marginal valuation:** go beyond the `linkedResource` production-goal heuristic to price Research (`ResearchAgreement`), Trade (`TradeAgreement`), and Political (`PoliticalAgreement`) agreements by realized net income/unlock timing, modified Authority upkeep payback (base 10% Authority production), lost annex window, early-termination risk, and rival win acceleration. Only request research for a locked agreement when its expected lifetime repays delaying competing developments.
- **Special terms:** captured agent returns (revalidating identity, owner, capturer, and assignment at confirmation), Guarantee of Safety (`AssassinationTreaty`), Tributary (`MilitaryPressure`), Corrino's Imperial Mandate, and Vernius's Harmless Gadget. Enable each only after verifying direction, effects, refusal consequences, and legal combinations; keep test/hidden/conquest-only entries out of skirmish menus.
- **Gifts:** strategic one-sided transfers (e.g., funding a distant defender against a leader) are unbuilt (currently blocked by the weight rule and unverified payoff).
- **Incoming goods-band valuation:** incoming offers currently check only the Spice tax gap and council Influence reserve; add valuation for Solari/Plascrete/Intel goal bands only after live runs show what overpaying costs.
- **Non-binding promises:** never bundle unenforceable promises (votes, future attacks, sparing villages, avoiding shares) into trade offers.

## 2. Unbuilt adviser interface and restrictions

- **Wake events:** add sidecar wakes for upcoming deadlines and newly legal trade partners.
- **Exact-offer quote binding:** bind a short-lived `proposeTrade` quote against current game facts (faction, counterparty, complete terms, maximum costs, policy revision, deadline), rejecting any engine-added pact, changed quantity, substituted partner, excess fee, or forced style unless approved.
- **Restrictions beyond `forbidDeclaration`:** no-gifts, Intel transfer, assassination, and economic-victory scopes remain unsupported because writers (such as `choam._stake_buy`, vanilla `checkCHOAMShares`, and `victory.py`) lack vetoes. Never advertise a restriction until every relevant writer enforces it. For economic victory, keep three distinct scopes: a preference (devalues route), a strategy exclusion (removes from own finish choices and route spending while keeping threat detection and defensive buys), and a purchase ban (covers all voluntary acquisitions including vanilla and blocking buys). Recompute from the current race when a restriction expires.

## 3. Live verification and evaluation still needed

1. **Agreements live:** run a match producing agreement bundles (`tradeledger <log> --attempts` should classify unlocked failures as `treaty_not_unlocked`) and verify tolerance-free settlement (`snap` currently lacks Intel, Authority, and treaty costs) plus realized agreement rate changes.
2. **Autonomous trading live:** run `spiceshort`, `spicenone`, and `goodsshort` with no sidecar/goals/provider; measure shortfalls covered before tax, failed taxes, concessions, escrow time, rival progress, displaced votes, and sensible declines.
3. **Adviser requests & fault injection live:** run `allocateBallot` on `pivot4` after `cnest why soon` (checking whether goal polling runs while the council pauses the game clock and the engine's vote cost beyond free votes); inject stale responses, reordered callbacks, duplicate IDs, file replacement, human takeover, provider outage, and reload against a live match, proving blocked requests spend nothing and do not halt unrelated local actions (`cnact`).
4. **Steering comparison:** compare no sidecar, observing only, scripted, bounded random, and model advice on matched seeds, rotations, and fixed opponent lineups with normal starts and enabled victories ([STRATEGY-FEEDBACK.md](STRATEGY-FEEDBACK.md)). Report delivery, compliance, effectiveness, win outcomes, timeouts/missed deadlines, and cost separately; simulated acknowledgments establish parsing/scheduling only.
