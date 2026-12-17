# Autonomous strategy and diplomacy: what is not built yet

Victory decisions, pair decisions, CHOAM, Governor, campaigns and declaration bans have local implementations.
Ordinary trades still rely on vanilla for generation and much of acceptance. [Autonomous diplomacy](AUTONOMOUS-DIPLOMACY.md)
describes the remaining trade and adviser work. [AI-POLICY.md](AI-POLICY.md) describes current behavior and
[progress.md](../progress.md) lists open live checks.
Principle that stays: every faction must form objectives, change partners, compare routes and finish a match with no
provider, sidecar, goals file or log reader running. Roleplay and adviser input only narrow or request choices; the same
local rules decide in all cases.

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

Built: hard restriction `forbidDeclaration` (scenario, runtime table, goals file v2 `rules`, steer op `rules`). Not
built or not run live: a real provider, and these kinds.

- **Preference** influences comparable choices ("favor trade with Vernius" yields if it would finance their victory);
  asserts no pact and gives no information.
- **Objective** asks a measurable result ("truce with Fremen by the next tax" is blocked if the grace period runs too
  long; "remain at peace through tax" is measured over the interval; external breach reported apart from a voluntary
  one). The local AI chooses the method.
- Hard restrictions beyond declarations (for example no resource exchange with a faction for a fixed time) are
  advertised only after every relevant writer enforces them; otherwise offer a preference. A broader ban on hostilities
  needs raids, offensive operations, indirect treaty breaks and vanilla paths covered.
- A model may add, replace and retract its own directives only inside its delegated faction and scope; it cannot relax
  a player restriction or delete an autonomous obligation. To stop an autonomous choice returning, request an explicit
  scoped exclusion with an end condition. The whole policy is validated at admission; a legal objective made
  unreachable by a rule is reported, and the best permitted alternative continues. Never waive a hard ban to win.
- Bound external goals (provisionally four per faction, survival outside the bound, one preferred victory route).
  Never let the model define its own success test.

**Exit check.** Add, pause, priority swap, failed replacement, target loss and cancellation while another goal
progresses; the preferred trading partner becoming a victory threat; soft loyalty against a hard prohibition; a
restriction bypass through vanilla, a stale reply after human intervention, a disappearing provider, expiry and reload.
Record blocked choices and their opportunity costs. Compare autonomous, scripted, random and model steering on matched
factions, maps, seats and horizons across repeats (scripted isolates execution quality, random exposes gains from merely
changing targets); keep roleplay adherence apart from competitive evaluation.

## Unverified design points from the first audit

- `tools/rules/peace.py` now limits the coalition shortcut to exactly one ImproveRelations on each side and no
  resources or agents either way. Check whether the assumed partner still shares the objective. Evaluate a Guarantee
  of Safety separately from a non-aggression pact.
- Default Conflict is weak evidence of a diversion (`common._bk_split`); compare visible engagement and arrival windows
  before discounting a leader's forces.
