# Strategy questions from expert play

Use these as hypotheses. Check the current rule, game data and faction notes before changing play.
Identify a missed opportunity, compare feasible alternatives and state the cost that could outweigh
the gain. Verify the effect in matched play. R5 refers to the victory readers in [REVERSING](../REVERSING.md).
Keep implementation status and unresolved measurements in [current work](../../progress.md).

| Id | Question or candidate | What to investigate |
|---|---|---|
| C1 | When Authority approaches its actual cap, compare buying an affordable Annex with saving for the current target. Protect dated commitments. | Track wasted income, time until the preferred target becomes affordable and villages held later. |
| C3 | Drop neutral villages from Atreides raid candidates (rule: Atreides.md) if vanilla's list doesn't already; the rule's data source is not found yet. | Atreides raid on a neutral village whose order ends `Invalid` |
| C5 | Harkonnen sietch timing (Savage Cleansing: Harkonnen.md): before the tech, sietch strikes score x0.7; after it, a fresh sietch is worth its Authority at Authority <= 360. | PillageSietch before the tech; Authority overflow after a strike |
| C7 | When an exposed rival target fails supply (`pressmode.py`/`vproact.py` already cover executable village pressure), price a neutral stepping-stone Annex if it shortens the exposed leg before the window closes. | Trace supply-blocked `pmwhy` refusals and stepping-stone reach gains by faction. |
| C8 | Verify whether early voluntary raids still leave the home front exposed to uncompensated losses (`oppcost.py` and `raidlaunch.py` already guard home sieges and price exposure). | Compare home losses, income gained, and recovery before adding any early-game penalty. |
| C9 | Check `aimod_cover` counts Vernius armed neural nodes (connected-only fire: Vernius.md) and the 2 Automated Militia per connected village. | sieges on Vernius villages sized without node fire, then lost |
| C11 | Extend Fremen liberation beyond DMZ/leader/Pillage-unavailable cases (`pressmode.py`/`oppcost.py` already price Jamis and Freedom Fighters) to prefer Liberate over Pillage on non-DMZ at-war villages when it can hold the 6 days. | Fremen pillages where a safe 6-day liberation was legal and affordable |
| C12 | Ecaz raids neutral villages about to become sanctuaries (pay: Ecaz.md); read eligibility from the trait, not geometry. | sanctuaries made from villages with no pillage before |
| C14 | Which active faction effects are missing from the shared combat estimate? | Compare predicted and observed results by location and composition. Check for bonuses already included in power, cover or terrain. |
| C15 | Which reserve protects a lead without delaying our finish (R5)? | Identify the exposed asset, time to reach it, cost of losing it and the value of the alternative use. |
| C17 | Add faction-specific operations for Ecaz and Vernius in `opsbrain/` (currently on the 4-op generic loadout in `opsbrain/loadouts.py`). | Separate missing prerequisites, purchase failure, invalid targets, slot conflicts, and mistimed casts before extending the owner. |
| C18 | Direct raid on a visible working enemy refinery (`raidlaunch.py`) when its loss interrupts spice income and pays after travel, retaliation, and return. | Verify the building-attack command independently; grade by confirmed destruction and later spice production. |
| C19 | Press-specific funding reserve at the point of conflict: coordinate espionage (`opsbrain/asnrace.py`, `agents.py`), CHOAM (`chbudget.py`), and research against the active plan's next limiting purchase and expiry without funding fallbacks twice. | Compare delayed supply drops, assault ops, or captures against competing assassination/CHOAM spending. |
| C20 | Debt-disband military cost (deferred until live `solcarry.py` insolvency checks): annotate threatened sites, commitments, and remaining defensive power before relief so cuts preserve a viable defense for the same deficit. | Track debt duration, missed taxes, lost production, rebuilds, recruit/disband cycles, casualties, and survival. |
| C21 | Wake decision owners on expiring combat openings (gated on live `openobs.py` `open` rows and `combatreview.py` `probable_miss` reports): trigger one fresh evaluation from survivors' position between scans and recheck effect/price on ownership change. | Paired benchmarks on time to effect, confirmed gains per opening, losses, missed defenses, and delayed base pushes. |

Other leads include councilor selection, treaty responses, militia replenishment and faction
abilities. Check engine eligibility, existing hooks and actual opportunities before treating a
missing log row as evidence that an ability is unused.

C1 competes with the Hegemony finish (built: `vheg`, Annex focus) for targets and Authority. Compare the devastation or liberation
lockout with the intended capture date. A newly neutral village can remain unavailable.
For earlier rejected ideas, check the original rationale in Git history before reviving them.
