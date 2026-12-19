# AI improvement plan: remaining work

Built items (§1 benchmark/pilot validation, §2 order-linked siege forecasts, §3a capture eligibility, §3b + CHOAM strategy, §4 visibility separation, `cost.py` scan instrumentation, and `destinations.py`/`world.py`/`fieldable.py`/`hegfinish.py` single-pass/single-tick perf optimizations, §5 order attribution and `rules/heal/defdiv.py`, §6 coalition `vstrike`/`muster`) live in code (see [README](../README.md#where-built-designs-live-their-plan-docs-are-deleted-git-history-has-them) and git history). Open live checks are tracked in [progress.md](../progress.md).

## 1. Follow-up performance (remaining §4)

- Check live `cost` rows after the `destinations.py`/`world.py`/`fieldable.py`/`hegfinish.py` pass. Next low-risk target if `hook.field` / `vsup` remains heavy: `tools/rules/vsup.py` (`vwk` keyed by `_global_map` instead of `_fac_map`, causing cross-faction eviction of `PathGrid.getFullPath` results).
- Accept performance-only changes only when equivalent-input tests preserve results, both boots pass `bcheck` frame/chain checks, and matched runs improve measured cost without losing responsiveness. Report scan counts, mean/upper-tail window cost, speed, memory, and log volume separately; instrument per-update maxima if stutter is the complaint.

## 2. Debt-disband military cost (deferred §6)

Only pursue if insolvency-driven defensive disbands recur after live checks of the `solcarry` carry model.

- Annotate each candidate's reachable threatened sites, live commitments, and power remaining before relief. Prefer cuts that preserve a viable defense when they cover the same deficit. Compare confirmed incoming funding, avoidable spending, and tax-safe sales (an unaccepted trade pays nothing).
- Reassess after crossing a military viability boundary while still permitting necessary cuts under persistent insolvency. Track debt duration, missed taxes, lost production, emergency rebuilding, recruit/disband cycles, casualties, and survival (never infer success from fewer disbands alone).

## 3. Structural and experiment guardrails (remaining §7)

Supplementing [README refactor checks](../README.md#code-structure-and-refactor-checks):

- Move one domain concern at a time with explicit imports (reducing wildcard imports of `rules.common` and removing the lazy dependency from `common.py` to council policy as callers migrate). Split candidate observation, evaluation, and dispatch in existing packages as those areas change while preserving diagnostic module names.
- Document ownership beside each new shared map (writer, key, perspective, validity, and release path). Prefer an existing owner and a short-lived result. Extract Python emitters before adding runtime calls, and check combined frame depth when a runtime split is required.
- Record one hypothesis, competing explanation, metric, and harm to watch in [strategyexp.py](../tools/strategyexp.py), citing archives and verdicts. Mark unexercised cases inconclusive and use a focused scenario. Revert an isolated behavior change when observed cost outweighs benefit while keeping useful diagnostics.
