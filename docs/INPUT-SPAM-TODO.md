# Command conflicts and input spam

Open work on commands that get re-issued or overridden. Policy: [AI-POLICY.md](AI-POLICY.md).
Micro implementation: `tools/rules/micro.py`; current checks: [progress.md](../progress.md).

## Current safeguards

| Area | Implemented behavior |
|---|---|
| Flee | `fskip` suppresses redundant Move sends |
| Attack | `askip` suppresses same-target resends; `astick` keeps a viable current target |
| Retreat | `rlatch` holds forced and vanilla retreat balances at or below RETREAT |
| Our moves | `ohold` keeps micro from immediately undoing a held move |
| Rally | Arrival hysteresis avoids Patrol create/Success loops |
| Direct raze | ArmySiege sends only to idle armies; busy armies use BC_DR_BUSY_T |
| Focus fire | `ffoc` shares a nearby target per faction and zone; `focus` rows are observed, combat benefit unverified |

## Read the right evidence

Use `dact` for command attempts. `micro` records state/target/point changes in `mode=changes`, not input counts.
Shared command attempts include the engine `result`, requested movement coordinates and the snapped destination (`tx`, `ty`). Worm moves include order ID and phase when available. `movement_samples` in JSON reports distance closed at the next observed command for the same army within five game seconds. A sample alone cannot establish arrival. `capconflict` identifies any competing live order (Military, Defense, Resupply, Patrol; field `ot`) during a recent campaign capture assignment. Review the action and priority before classifying a conflict.
Use `dstop` for order changes our rules make (`commands._order_change`): `k` stop or removeUnit, `src` the building rule, `oid`, `ph`, `ot` (order type index), `n` armies before the change, `a` the removed army, `f`. The engine `stop` row names no caller for our appended functions (277 of 414 were `<none>` in match 2026-12-15). Every rule sends its stops through the helper except worm flee, which logs its own `wflee` (migrates with step 6).
Run `tools/bcheck.py --commands` to inventory direct calls in emitted functions. The inventory includes wrappers and omits indirect calls.
A full-call audit requires `micro_repeats=true` in `testbed/ailog.json` and `testbed on`.
Use stable entity IDs for army attribution; old kind/position tracking can merge armies standing together.
Old full-stream percentages are not directly comparable with current change-only logs.

```powershell
ai-mod\mod.cmd log --events-jsonl --entity 7729 --event dact --strict
ai-mod\mod.cmd log --entity 7729 --around 06:59 --event dact --event micro
```

The logging validation match contains six Move/ArmyFight conflicts within 0.5 seconds for Harkonnen hero #7729,
from 06:59 to 12:38. This identifies the army, not the cause. Check command sources and fight context before
changing behavior. Source identity and coverage are in [logging-robustness.json](../validation/logging-robustness.json).

## Open work

| Priority | Question or candidate change | Required evidence |
|---|---|---|
| 1 | Can overlapping fights command the same army? Consider one owner per tick, with retreat precedence. | Trace stable army IDs and both fight contexts; distinguish intended Reposition from competing ownership. Campaign vs vanilla micro within 1 s (2026-12-16 Lardah archive): 4 per match (2 in the 15:08 baseline), e.g. Fremen 28571 ArmySiege on village 707 at 605.28 between micro's ArmyFight on its militia at 604.38 and 606.02. `_do_on` (our ArmyFight / ArmySiege) stamps no `ourmv`, so micro's our-hold does not cover it. |
| 2 | Militia target switching bypasses same-target suppression. Consider target hysteresis across one village's militia. | `adbg` target IDs and `dact` switches; compare focus fire and enemy losses. |
| 3 | Melee armies chase ranged targets more than 120 away. Consider a nearest-enemy target at the Attack site. | Command target distance, target changes and fight outcome. |
| 4 | Flee can be reset repeatedly even when its Move is suppressed. Consider preserving `lastMicroChangeTime` for an unchanged Flee point. | Full micro audit and Flee stuck-exit behavior; retreat outcomes must not worsen. |
| 5 | Strike and vanilla micro may choose different targets, then restart together after `done`. | `strike` start/end and `dact` sources for one stable army ID. |
| 6 | Verify our Move holds during worm flee, siege positioning, desert steps, leash and Resupply guard. | Per-army Move/ArmyFight alternation and hold expiry; extend ownership only for a reproduced conflict. Worm flee: reproduced in `wormtest` 19:56 (Fremen 2677: strike pass 1 re-sent the army at its target within 1 s of each of 4 flees; eaten) and gated by `STRIKE_WORM_HOLD`: no strike re-send after 262 flees in the 20:18 match. There, vanilla micro's Attack re-sent Harkonnen 1952 4-5 s after each of 6 flees (past OUR_HOLD_T 4 s; eaten), now gated by `MICRO_WORM_HOLD`, not yet seen live. Other commands with no `src` re-command fleeing armies too; their vanilla callers are not traced. |
| 7 | Check repeated Siege Action sends and Waiting/Resupply cancel loops. | `dact` plus order IDs; prove a resend changes movement before adding suppression. |

## Army ownership audit (2026-12-16, archive 20261216-141526-3da08637-6ef70dfd03, ~88 game min, 4 factions)

Tool: `.venv\Scripts\python.exe tools\ownership_report.py LOG [--from MIN --to MIN] [--by-minute] [--json]` (read-only;
conflicts, claim breaches, whole-order cancels, emergency-lost missions, `strat` press launches per faction and minute).
Measured: conflicts 110 (ours/ours 28, ours/vanilla 82; top pairs strike vs vanilla ArmyFight 24, campaign Move vs vanilla Move 18,
campaign vs strike 8, campaign vs worm flee 6); claim breaches 0 (writers asking more than a live Military claim; `claimx` 3550
refusals worked); whole-order cancels 104 with up to ~320 collateral armies (rally 52, worm flee 23 = intended group flee,
hunt 15 = its own order, rsguard 7); missions lost to an emergency 21 (worm flee 15 on one hunt target, vanilla fight retreat 6,
none resumed); 20 presses, 0 got a Military order within 15 s, 4 (Harkonnen, campaign-owned armies held 65 / 90) had a
vanilla siege pick refused by a claim in the next 60 s, 16 show no ownership evidence.
Premise broken: `AIOrder.removeUnit` cancels the whole order before phase Action (REVERSING), and Patrol / Resupply / Defense
orders sit at phase 3. So the rsguard turn-around's and the capture yield's removeUnit cannot keep the other armies' order; only a Military order
in Action keeps them. A true one-army extraction (remove from `units` and `unitPaths` without the cancel) is unbuilt; the
shuttle-null bug (REVERSING) says unitPaths and units must stay in step. Until then the rule is to leave a multi-army order's
army alone (`RALLY_KEEP_GROUP`, rally.py).
Live acceptance: `ownership_report` on the next two archives with RALLY_KEEP_GROUP on: whole.rally 0 outside Patrol and sole-army
orders (was 52), `rally` rows per faction not below half of baseline (the gather still happens), no rise in conflict.ours/ours,
no new `capconflict`, Resupply `end` Cancel count down.

Historical Attack/Flee role flips persisted after the warzone retreat latch. Do not treat that observation as
proof the latch failed: per-army roles and warzone retreat are different decisions.

Vanilla `AIUnits.unitMicroManagement`, `changeArmyMicro`, `$HScoring.enemies` and
`Entity.getFightingTarget` are the relevant code paths. Resolve by name; function IDs and source line numbers
from the original investigation are stale after file splits. Hook details remain in [REVERSING.md](REVERSING.md).
