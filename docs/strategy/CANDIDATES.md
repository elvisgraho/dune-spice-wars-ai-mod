# Strategy questions from expert play

Use these as hypotheses. Check the current rule, game data and faction notes before changing play.
Identify a missed opportunity, compare feasible alternatives and state the cost that could outweigh
the gain. Verify the effect in matched play. R5 refers to the victory readers in [REVERSING](../REVERSING.md).
Keep implementation status and unresolved measurements in [current work](../../progress.md).

| Id | Question or candidate | What to investigate |
|---|---|---|
|---|---|---|
| C1 | When Authority approaches its actual cap, compare buying an affordable Annex with saving for the current target. Protect dated commitments. | Track wasted income, time until the preferred target becomes affordable and villages held later. |
| C2 | Harkonnen (`InstillFear` blocks the +100% `Pillaged` Annex cost) and Smugglers (`AegisoftheUnderworld` zeroes the penalty) may raid their own top-3 Annex picks; others keep `RAID_KEEP`. A pillaged village is untargetable 20 days (`Devastated`). | their raids skipping next-door villages they later annex at full cost |
| C3 | Drop neutral villages from Atreides raid candidates (rule: Atreides.md) if vanilla's list doesn't already; the rule's data source is not found yet. | Atreides raid on a neutral village whose order ends `Invalid` |
| C5 | Harkonnen sietch timing (Savage Cleansing: Harkonnen.md): before the tech, sietch strikes score x0.7; after it, a fresh sietch is worth its Authority at Authority <= 360. | PillageSietch before the tech; Authority overflow after a strike |
| C6 | Which reachable action actually delays the leader's route (R5)? Compare denial, racing and intervention using the existing victory pass. | Inspect the route, next scoring event, action time and observed delay. A large lead alone cannot justify lowering every attack margin. |
| C7 | Can an early attack exploit a visible gap before the defender gains reinforcements or defenses? | Trace missed legal targets, the launcher's refusal and the relief window by faction. |
| C8 | When does an early raid leave the home front exposed? | Compare losses at home, income gained and time away. Check supply and recovery before adding an early-game penalty. |
| C9 | Check `aimod_cover` counts Vernius armed neural nodes (connected-only fire: Vernius.md) and the 2 Automated Militia per connected village. | sieges on Vernius villages sized without node fire, then lost |
| C10 | Is a useful main-base building being skipped? Check the vanilla candidate list and `includeMB` in the building path. | Compare available slots, affordability after commitments and the marginal return of the village alternative. |
| C11 | Fremen raid on an at-war village issues Liberate when the force can hold the 6 days (bonuses: Fremen.md); the freed village is neutral and untargetable 20 days. | Fremen pillages where a safe liberation was affordable |
| C12 | Ecaz raids neutral villages about to become sanctuaries (pay: Ecaz.md); read eligibility from the trait, not geometry. | sanctuaries made from villages with no pillage before |
| C13 | Can tax and captures close out a Hegemony win (R5)? Include only captures that can actually finish by the deadline. | Check tax eligibility, independent forces, total Authority and actual completion time before relaxing spacing. |
| C14 | Which active faction effects are missing from the shared combat estimate? | Compare predicted and observed results by location and composition. Check for bonuses already included in power, cover or terrain. |
| C15 | Which reserve protects a lead without delaying our finish (R5)? | Identify the exposed asset, time to reach it, cost of losing it and the value of the alternative use. |
| C16 | Does the existing `doctrine.py` gear picker select and equip the intended legal set? | Check mode, candidate availability, cost, changes and realized benefit before editing the parsed tables. |
| C17 | Which operations lack a usable path through `opsbrain/`? | Separate missing prerequisites, purchase failure, invalid targets, slot conflicts and mistimed casts. Extend the existing owner for a verified gap. |

Other leads include councilor selection, treaty responses, militia replenishment and faction
abilities. Check engine eligibility, existing hooks and actual opportunities before treating a
missing log row as evidence that an ability is unused.

C1 and C2 compete with C13 for targets and Authority. Compare the devastation or liberation
lockout with the intended capture date. A newly neutral village can remain unavailable.
For earlier rejected ideas, check the original rationale in Git history before reviving them.
