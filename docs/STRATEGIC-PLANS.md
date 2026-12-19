# Autonomous strategy and diplomacy: what is not built yet

Victory decisions, pair decisions, CHOAM, Governor, campaigns and declaration bans have local implementations.
Mod factions generate ordinary trades locally and still defer some incoming decisions to vanilla.
[Autonomous diplomacy](AUTONOMOUS-DIPLOMACY.md) covers local trade, treaties and voting. [AI-POLICY.md](AI-POLICY.md) describes current behavior and [progress.md](../progress.md) lists open live checks.

Every faction must form objectives, change partners, compare routes and finish a match with no provider, sidecar, goals file or log reader running.

## Step 4: release gate (not run)

With no external process, show the opening scenario (a rival nears a win, a truce with a second rival buys time to
intervene) through a truce or refusal, a changed deadline and a continued independent activity. Compare target
retention, missed opportunities, losses and time to the next scoring event against the previous revision with
`tools/revcompare.py` over several seeds per revision (a single pair only shows a direction). Stop adding abstractions
if the decisions are unchanged. Use normal resources and enabled victories for wins; the documented
[benchmark](TESTBED.md#benchmark-normal-resource-and-late-game-several-seeds-rotated-seating-baseline-vs-experimental)
disables Hegemony, political and economic victory, so use focused scenarios for deadline accuracy, lost home territory,
failed taxes and parallel progress. Claim stronger play only when comparable match outcomes support it.

## Step 9 remainder: adviser controls

[LLM steering](LLM-STEERING.md#scope-of-control) owns external authority, strategy restrictions, negotiated trade, Landsraad voting, peace and roleplay. The [release checks](LLM-STEERING.md#release-checks) cover directive changes and independent play.

## Unverified design points from the first audit

- Default Conflict is weak evidence of a diversion (`common._bk_split`); compare visible engagement and arrival windows
  before discounting a leader's forces.
