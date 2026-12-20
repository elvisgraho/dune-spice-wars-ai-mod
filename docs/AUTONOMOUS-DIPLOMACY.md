# Autonomous diplomacy: remaining local work

Built pieces live in code (see [README](../README.md#where-built-designs-live-their-plan-docs-are-deleted-git-history-has-them) and [AI-POLICY](AI-POLICY.md)): shared trade executor `aimod_texec` with vanilla `doTrade` disabled for mod factions (`rules/trade.py`, `rules/tradegoods.py`), Spice tax and goods needs (`tneed`/`tquote`/`tlink`), incoming Spice/Influence valuation, council observation and Diplomatic Congresses (`rules/council.py`, `rules/cgwar.py`), v3 request transport, `forbidDeclaration`, and `dchk` / [tradeledger.py](../tools/tradeledger.py). External delegated control (v4 voting/trade/peace commands, chat panel, and MCP server) is shipped in `tools/steer/` and `rules/{council,trade,peace}pledge.py` (see [AI-POLICY](AI-POLICY.md) and [TESTBED](TESTBED.md#commands-v4)). Open live checks are tracked in [progress.md](../progress.md).

Principle: every faction must play a complete match autonomously with no adviser, sidecar, goals file, or log reader.

## 1. Unbuilt local trade valuation and terms

- **Agreement marginal valuation:** go beyond the `linkedResource` production-goal heuristic to price Research (`ResearchAgreement`), Trade (`TradeAgreement`), and Political (`PoliticalAgreement`) agreements by realized net income/unlock timing, modified Authority upkeep payback (base 10% Authority production), lost annex window, early-termination risk, and rival win acceleration. Only request research for a locked agreement when its expected lifetime repays delaying competing developments.
- **Special terms:** captured agent returns (revalidating identity, owner, capturer, and assignment at confirmation), Guarantee of Safety (`AssassinationTreaty`), Tributary (`MilitaryPressure`), Corrino's Imperial Mandate, and Vernius's Harmless Gadget. Enable each only after verifying direction, effects, refusal consequences, and legal combinations; keep test/hidden/conquest-only entries out of skirmish menus.
- **Gifts:** strategic one-sided transfers (e.g., funding a distant defender against a leader) are unbuilt (currently blocked by the weight rule and unverified payoff).
- **Incoming goods-band valuation:** incoming offers currently check only the Spice tax gap and council Influence reserve; add valuation for Solari/Plascrete/Intel goal bands only after live runs show what overpaying costs.
- **Non-binding promises:** never bundle unenforceable promises (votes, future attacks, sparing villages, avoiding shares) into trade offers.

## 2. Live verification still needed

- Confirm accepted agreement rate changes match data (`snap` before/after) and realized Trade Agreement net Solari.
- Check whether resource priority order (Influence, Solari, Plascrete, Intel) loses a decisive purchase when two needs are open simultaneously (`tneed`).
- Check human acceptance against weight ratio (`dans`).
- Verify tax compliance, offer cap, council reserve preservation, treaty break regret, and leader funding across comparable runs.
