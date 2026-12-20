# Combat feedback: remaining unbuilt work

Built pieces live in code (git history has the full proposal and archive notes):
- **Outcome reconstruction & delivery:** [combatreview.py](../tools/combatreview.py) (v5/`.c5`, wired into [strategyreview.py](../tools/strategyreview.py), [logfeedback.py](../tools/logfeedback.py), [strategyagg.py](../tools/strategyagg.py) `--combat`, and [mod.py](../tools/mod.py) `review_fresh_match`).
- **Engine outcome events:** [combatobs.py](../tools/rules/combatobs.py) (`sown`, `sdone`, bounded aggregated `edmg`, `edead`, pre-removal `bdead`, transition + heartbeat `occ`, instrumented in `cost.py`), vanilla `dact` `result` in [inject.py](../tools/inject.py), and `footalt` `sa`/`ok`/`r` in [muster.py](../tools/rules/bkcamp/muster.py).
- **Pre-selector opening observer (read-only):** [openobs.py](../tools/rules/openobs.py) (sight-gated, change-gated, bounded `OPEN_MAX_TGTS = 4` `open` rows on `OPEN_T = 10` s cadence and `OPEN_FAST_T = 2` s survivor wakes, `obs.open`/`obs.open.skip`) + offline `probable_miss` / departure-slack classification in [combatreview.py](../tools/combatreview.py).
- **Combat behavior fixes:** [world.py](../tools/rules/world.py) (`_build_cover1` silences turret cover on `SiegeComponent.occupier != null` + `canFight`/`get_isWorking`), [release.py](../tools/rules/release.py) + [siegekeep.py](../tools/rules/heal/siegekeep.py) (`contested` guard, `owner_pw` reserve, deduplicated uncommitted nearby friendly re-forecast before `sinc`), and [focus.py](../tools/rules/focus.py) (retain one eligible `occupiedStructure` keeper, score `contestingStructure` blockers `why: contest`, drop distant non-contesting runners).

## Wake decision owners on expiring openings (unbuilt)

Once live `open` rows + `combatreview` `probable_miss` reports confirm recurring missed openings between scans:
- Request one fresh evaluation from survivors' position when they become available between scans, and recheck intended effect/price on ownership change before committing.
- On refusal, compare legal denial, withdrawal, and continuing; release unused claims/reservations while keeping launch checks, truce constraints, and decisive base pushes intact.
- Compare behavior changes via [paired benchmarks](TESTBED.md) across fresh seeds and seats (time to effect, confirmed gains per eligible opening, control time, enemy removals, capability downtime vs friendly losses, missed defenses, delayed base pushes, and wins).
