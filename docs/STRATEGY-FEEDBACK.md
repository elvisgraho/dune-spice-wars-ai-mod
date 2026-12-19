# Four-player strategy review: remaining work

Built pipeline tools and instrumentation live in code (see [README](../README.md#where-built-designs-live-their-plan-docs-are-deleted-git-history-has-them) and git history; former `STRATEGY-EVIDENCE.md` deleted): [matchoutcome.py](../tools/matchoutcome.py), [strategyreview.py](../tools/strategyreview.py), [strategypush.py](../tools/strategypush.py), [strategypairs.py](../tools/strategypairs.py), [strategyagg.py](../tools/strategyagg.py), [strategyexp.py](../tools/strategyexp.py), [econjoin.py](../tools/econjoin.py), [pilotcheck.py](../tools/pilotcheck.py), [bench.py](../tools/bench.py), [benchmetrics.py](../tools/benchmetrics.py), `vdec`/`did`/`vd` decision records, `rdev`/`bdone`/`hadd`/`chtx`, assassination rows (`opsbrain/assassin.py`), and coverage scenarios (`pivot4*`, `choamcouncil*`, `assassim`). Open live checks are in [progress.md](../progress.md).

## 1. Launch record and review joins

- **Launch & session metadata:** starting positions (from first-army `seat` rows), macro press times, and steering history beyond the goals file hash remain absent from the launch record.
- **Resource slack & pending events:** link competing uses of the same remaining resource (Influence across war/ballot/peaceful annex, Solari across shares/Cell Search, agents across infiltration/defense, next research slot) after hard payments and reservations; extend pending events beyond Hegemony, CHOAM, and Governor; add assassination effects, Authority spend (beyond `snap` stock), and failed operations beyond `wfail`.
- **Follow-up horizon & attack ledger:** measure episode effects at the next review (currently measured at cut or window end), and join `raid`/`bkcamp` attack rows (reachable power, supply, transport, weather/worm disruption, reinforcement, recovery) into the Hegemony ledger.

## 2. Diplomacy and social analysis

- **Pre-event partner forecasts:** record partner expectations before the event so reports can compare expected vs delivered support (distinguishing impossible, compelled, declined, partial, redirected, and unobservable) without inventing a permanent loyalty score.
- **Swing-voter & trade-beneficiary attribution:** replay council tallies with each swing voter's votes removed or legally shifted (respecting increments, locks, tie rules, and bounds when incomplete); join trade ledger settlements to identify which purchase, vote, operation, or defense each side funded and who else benefited.
- **Reversals & human games:** track reversal sequences (prior signal, exposure, visible warning, surprise cost, recovery—without inferring intent) and keep human matches separate from self-play.

## 3. Sparse instrumentation still missing

- **Decision linkage:** `order` rows remain unstamped (joined offline by faction and latest `vdec`); recorded wait alternatives, expected coalition contributor/arrival, and pair/CHOAM expected effects and deadlines remain null until their owners model them.
- **Assassination:** `SendAssassin` arrival and per-agent picks (currently order rows only).
- **Campaign reach in planner:** `victory.py` currently reads `bcrr` as informational (`rch`/`ru`) only; feeding campaign reach into planner decisions remains open pending live checks.

## 4. Post-pilot offline win model

- Only after enough clean enabled-victory finishes (`bench.py --tier enabled --focal`), test an offline win-probability model from decision-time observations against faction/seat and current-race baselines on held-out matches, seeds, and revisions. Check calibration and prediction error; validate any proposed policy change through matched experiments, never by the model's score, and keep the model outside the game.
- Offline tests protect session isolation, stale observations, duplicates, forced vs voluntary effects, missing data, cutoffs, and attribution—never pinning choices, timings, win rates, or scoring formulas.
