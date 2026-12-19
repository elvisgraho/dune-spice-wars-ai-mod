# AI improvement plan: remaining work

Built items (§1 benchmark/pilot validation, §2 order-linked siege forecasts, §3a capture eligibility, §3b + CHOAM strategy, §4 visibility separation and `cost.py` scan instrumentation, §5 order attribution and `rules/heal/defdiv.py`, §6 coalition `vstrike`/`muster`) live in code (see [README](../README.md#where-built-designs-live-their-plan-docs-are-deleted-git-history-has-them) and git history through `e1d124d`). Open live checks are tracked in [progress.md](../progress.md).

## 1. Performance and caching (remaining §4)

Wait for live `cost.py` scan measurements (`pass.bkill`, `heg.*`, `hook.field`, `hook.forecast*`) before adding broad caching.

- Respect the existing `VH_T` scan throttle and landing invalidation. Inside one scan, collect live captures first, evaluate reusable village facts once per subject and permitted perspective, and cache expensive power checks lazily after cheap eligibility and time bounds. Recompute cumulative Authority, prior picks, and arrival order per slot. Avoid unbounded per-army maps.
- If duplicate public work remains, compute only common observations once per simulation interval. Keep faction decisions and proposals on their own schedules, and never cache a decision across a change of owner, visibility, war, supply, mission membership, or forecast horizon.
- Profile [heal/destinations.py](../tools/rules/heal/destinations.py) (`hook.unsafe`) next. Reuse shared threat components within one evaluation pass only; keep self exclusion, route crossings, sticky destination, and current rally danger candidate-specific.
- **Accept** a performance-only change only when equivalent-input comparisons preserve results, both boots pass frame and chain checks, and repeated matched runs improve measured cost without losing responsiveness. Report scan counts, mean and upper-tail window cost, simulation speed, memory, and log volume separately; instrument per-update maxima if stutter is the complaint.

## 2. Debt-disband military cost (deferred §6)

Only pursue if insolvency-driven defensive disbands recur after live checks of the `solcarry` carry model.

- Annotate each candidate's reachable threatened sites, live commitments, and power remaining before relief. Prefer cuts that preserve a viable defense when they cover the same deficit. Compare confirmed incoming funding, avoidable spending, and tax-safe sales (an unaccepted trade pays nothing).
- Reassess after crossing a military viability boundary while still permitting necessary cuts under persistent insolvency. Track debt duration, missed taxes, lost production, emergency rebuilding, recruit/disband cycles, casualties, and survival (never infer success from fewer disbands alone).

## 3. Structural and experiment guardrails (remaining §7)

Supplementing [README refactor checks](../README.md#code-structure-and-refactor-checks):

- Move one domain concern at a time with explicit imports (reducing wildcard imports of `rules.common` and removing the lazy dependency from `common.py` to council policy as callers migrate). Split candidate observation, evaluation, and dispatch in existing packages as those areas change while preserving diagnostic module names.
- Document ownership beside each new shared map (writer, key, perspective, validity, and release path). Prefer an existing owner and a short-lived result. Extract Python emitters before adding runtime calls, and check combined frame depth when a runtime split is required.
- Record one hypothesis, competing explanation, metric, and harm to watch in [strategyexp.py](../tools/strategyexp.py), citing archives and verdicts. Mark unexercised cases inconclusive and use a focused scenario. Revert an isolated behavior change when observed cost outweighs benefit while keeping useful diagnostics.
