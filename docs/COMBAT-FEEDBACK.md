# Combat feedback: remaining unbuilt work

Built pieces live in code (git history has the full proposal and archive notes):
- **Outcome reconstruction & delivery:** [combatreview.py](../tools/combatreview.py) (wired into [strategyreview.py](../tools/strategyreview.py) v5/`.c2`, [logfeedback.py](../tools/logfeedback.py), [strategyagg.py](../tools/strategyagg.py) `--combat`, and [mod.py](../tools/mod.py) `review_fresh_match`).
- **Engine outcome events:** [combatobs.py](../tools/rules/combatobs.py) (`sown`, `sdone`, bounded aggregated `edmg`, `edead`, pre-removal `bdead`, transition + heartbeat `occ`, instrumented in `cost.py`), vanilla `dact` `result` in [inject.py](../tools/inject.py), and `footalt` `sa`/`ok`/`r` in [muster.py](../tools/rules/bkcamp/muster.py).
- **Combat behavior fixes:** [world.py](../tools/rules/world.py) (`_build_cover1` silences turret cover on `SiegeComponent.occupier != null` + `canFight`/`get_isWorking`), [release.py](../tools/rules/release.py) + [siegekeep.py](../tools/rules/heal/siegekeep.py) (`contested` guard, `owner_pw` reserve, deduplicated uncommitted nearby friendly re-forecast before `sinc`), and [focus.py](../tools/rules/focus.py) (retain one eligible `occupiedStructure` keeper, score `contestingStructure` blockers `why: contest`, drop distant non-contesting runners).

## 1. Read-only pre-selector opening observer (unbuilt)

Add a read-only observer before selector filters (`capmode`, `raid`, `focus`, `micro`) after fights/order ends and on idle/patrolling groups during the existing [awareness pass](../tools/aware.py), using each faction's own sight and public info only (never calling `_cap_rem` or rerunning selectors/forecasts):

1. Record local visible rival villages, buildings, and contact groups independently of candidate lists (actor IDs, readiness, supply, mission, claim expiry, current action; keep fastest plausible effect and highest strategic value per class, actual choice, and bounded sample of rejects).
2. Assign a decision sequence per faction to prove whether each selector (`capmode`, `muster`, `vstrike`, Annex, `raid`, `hunt`) ran, returned early, saw the pair, rejected it, ranked another higher, or dispatched; report coverage gaps if a cycle did not close or budget ran out.
3. Compute conservative vs optimistic latest useful departure offline against earliest credible relief; flag a **probable miss** only with complete coverage, same available force, conservative advantage, and time to act. Validate on paired quiet/contested/silenced/unreachable setups before acting on alerts.

## 2. Wake decision owners on expiring openings (unbuilt)

Once the observer above confirms recurring missed openings between scans:
- Request one fresh evaluation from survivors' position when they become available between scans, and recheck intended effect/price on ownership change before committing.
- On refusal, compare legal denial, withdrawal, and continuing; release unused claims/reservations while keeping launch checks, truce constraints, and decisive base pushes intact.
- Keep comparing behavior changes via [paired benchmarks](TESTBED.md) across fresh seeds and seats (time to effect, confirmed gains per eligible opening, control time, enemy removals, capability downtime vs friendly losses, missed defenses, delayed base pushes, and wins).
