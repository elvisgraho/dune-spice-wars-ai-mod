# Keeping a decisive attack together: remaining work

Items 1–3 (march membership and `bkstate.home_late`, `rules/leave.py`, and `rules/focus.py`) are built (see [README](../README.md#where-built-designs-live-their-plan-docs-are-deleted-git-history-has-them) and [AI-POLICY](AI-POLICY.md)); their live checks are in [progress.md](../progress.md). Recruit response to a rebellion is out of scope (vanilla recruits; nothing to command).

## 4. Extend concentration beyond base-kill (unbuilt)

Gate on live `killplan` verification that items 1–3 work.

- For a decisive late-game village capture or field battle, compare the concentrated attack against continuing separate jobs.
- Group the available force when it changes the likely winner before relief or a victory deadline.
- Let the existing order own that group until the contest is settled, then release surplus units.
- Keep small raids, easy expansion, rebel cleanup, and routine defense on current sizing. No permanent reserve percentage, global late-game switch, or LLM dependency.

## Verification criteria

Compare one change at a time against the same merged baseline, scenario, and seeds, separating command attempts from accepted actions and damage:

- **Killplan:** power arriving together, base damage per attempt (including aborted attempts), time to the next damaging attack, base kills before a rival wins, and attacker losses; check runners, real blockers, nearly dead bases, worm splits, and absent partners.
- **Ordinary resources:** village losses, time to clear rebels with spare troops, expansion, veteran losses, home-base survival, and wins (including deliberate human baiting). A faster first kill that costs the base race is a regression; missing encounters are inconclusive.
- **Offline tests:** ownership, stale-state cleanup, invalid targets, rejection handling, and both boot builds only (never freeze rankings, stack sizes, timings, or preferred tactics).
