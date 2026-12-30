# Current work

Behavior rules: [AI-POLICY.md](docs/AI-POLICY.md). Engine facts: [REVERSING.md](docs/REVERSING.md). Commands and log rows: [TESTBED.md](docs/TESTBED.md). Done items are deleted, not annotated; `git log` holds the history.

## Baseline

- **Architecture Overhaul (`c64a56f..0110455`, live-verified in Matches #152–154):**
  - Compiler & runtime (`c64a56f`, `2b40525`): CSE + constant/string hoisting, `i32`/`f64` pool dedup, `'thr:'` throttle isolation, 11 cached HL helpers, `bkcamp` split into 8 sibling functions (`125.8 KB -> 1.9 KB` entry frame; mod ops `-29.3%`), `bcheck` headroom/downcast & `namecheck` schema checks.
  - Decisions & structure (`c30ce7c`, `9d4206e`, `2dc8301`, `802fe69`, `0110455`): unified `budget.py` reserve ledger (Solari/Influence/Authority/Intel), `stratframe.py` + `pairsched.py` two-pass diplomacy scheduler, `bkstate`/`council/`/`building_policy`/`factions` consolidation, and adversarial audit fixes (`0110455`).
- **Campaign & Combat-Ops Hardening (`008c5cf..cb7eb9a`):**
  - `008c5cf`: Final launch threshold for troop reservations/diversions, reachable muster protection from early rate estimates, regroup quota reset on transition, and paired `MDefenseSabotage` + `MGearSabotage` gun credit for prepared solo attackers with forward staging & field advantage.
  - `0d632b4`: Regional gun-only scoring for combat operations, local-mech requirement for EMP, paired-sabotage reservation during reachable musters, and ceasefire/jamming/active-effect guards.
  - `fce291b` & `cb7eb9a`: Two-pass village reinforcement coordination using committed troops, exclusion of holds/rejects/withdrawals/distant fights from partner arrival reports, and coalition reinforcement / strength decision logging.
- **Match #152–154 Follow-Up Fixes (working tree):**
  - `solcarry.py`: Waive `RECRUIT_ECON_HEADROOM` (`+20 Sol/d`) during Phase-0 mobilization of an active non-voluntary `PLAN_LEVEL >= 2` campaign when `cpf >= 6` and live `soln > 0`, keeping `carry >= unit_floor()` bankruptcy protection (`soldis == 0`).
  - `armyclaims.py`: Block vanilla `Liberate`/`Pillage` (`qprio=1`) from bypassing `P_RALLY` or pulling non-spare `_campaign_owned` armies out of an active `PLAN_LEVEL >= 2` Phase-1 Muster (`SPARE_ARMY`, `REL_ARMY`, `FOOT_ANNEX`, and home defense preserved).

## Recent Live Runs (Matches #152–154)

- **#152 (`hark-sce`, `802fe69` pre-`0110455`):** Loss — Ecaz Hegemony `g=7,504` (`HEALTH OK`, `0` invalid/traps/`soldis`/`bstall`, `10/10` taxes, `Foliage` `100% -> 69%`). Live-confirmed `0110455` audit fixes, `008c5cf` press/quota fixes, `0d632b4` border sabotage fix, and `Liberate Qadbu` (`n=15`) Phase-1 Muster pull (fixed in `armyclaims.py`).
- **#153 (`corrino-dom`, `0110455`):** Loss — Harkonnen Hegemony `g=6,469` (`HEALTH OK`, `0` invalid/traps/`soldis`/`bstall`, `8/8` taxes, `Carthag` `99% -> 34%`). Verified `0110455`; exposed Phase-0 `RECRUIT_ECON_HEADROOM` freeze (fixed in `solcarry.py`) and solo `CP=55` viability bar (addressed in `008c5cf`).
- **#154 (`hark-afv`, `0110455`):** Loss — Vernius Hegemony `g=5,403` (`HEALTH OK`, `0` invalid/traps/`soldis`/`bstall`, `7/7` taxes, `0` worm deaths, `Annex 9/9`). Verified `0110455`; exposed solo `pot_bar` vs `1.25M`-gun `IxianCore` (addressed by `008c5cf` paired-sabotage credit).

## Pending Live Verification

- **Campaign, combat ops & mobilization (`008c5cf..cb7eb9a` + working tree):**
  - Re-run `hark-sce`, `corrino-dom`, and `hark-afv` to verify: paired-sabotage `pot_bar` credit enters Phase 1 cleanly with full CP + forward staging; `Liberate`/`Pillage` does not steal non-spare Phase-1 Muster armies; Phase-0 non-voluntary `intervene` rebuilds after wipes with `cpf >= 6` & positive `soln` (`0` `soldis`); regional `fieldops` skips 0-gun border sabotages; `fce291b`/`cb7eb9a` village reinforcement logs show clean coalition arrival accounting.
- **Espionage & agent transfers (Steps 91–94, offline-checked only):**
  - **Step 94 (`opbuy`):** Restored offers (Atreides Cease Fire, Corrino EMP Bomb) appear once; optional cells preserve the 500-Intel launch reserve.
  - **Step 93 (Assassins):** Early training leaves Intel for unpaid cells + launch; last-cell defense diversion dispatches an available replacement below the `0.75` factor threshold.
  - **Step 92 (Rival postings / `asnskip`):** Pre-launch cell progress is credited in `asnskip`/`opatg`; multi-rival staffing does not stall Counter-Intel.
  - **Step 91 (`agmove dst`, Oppression storm legality, councilors):** Confirm Guild stops at its 1–2 agent target, Oppression skips storm-blocked villages, and Tessia/Piter/Cron+Feyd paths behave as intended.
- **Broader coverage & release gate:**
  - Verify all 4 wincons across non-core factions (Ecaz, Vernius, Fremen, Atreides, Smugglers) and multi-seed Domination/Hegemony (`revcompare.py`), followed by a human-vs-AI match.
