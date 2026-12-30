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
- **Harkonnen 4-Match Round & Fixes (`675e835`, `8f659d6`):**
  - `675e835`: Waived `solcarry.py` `RECRUIT_ECON_HEADROOM` (`+20 Sol/d`) during Phase-0 mobilization of active non-voluntary `PLAN_LEVEL >= 2` campaigns when `cpf >= 6` and live `soln > 0`; blocked vanilla `Liberate`/`Pillage` (`qprio=1`) from pulling non-spare `_campaign_owned` armies out of Phase-1 Muster (`armyclaims.py`).
  - `8f659d6`: Scoped `worm.py` `_worm_cohort_rock` to `12s` + `WORM_NEAR` of the flee position (`wfledx`/`wfledy`), extended Phase-2 `bkcamp/go.py` `kdue` up to `+60s` on worm holds, and restricted `spicearb.py` `tfloor=0` CHOAM-crisis waiver to imminent wins before Tax Day (`cdl < rem_d` or `cdl <= 5d`).

## Recent Live Runs (Matches #155–158 — Harkonnen 3W–1L, 3–0 on `8f659d6`)

- **#155 (`hark-sce`, `675e835`):** Loss — Smugglers Economy `g=7,340` (`HEALTH OK`, `0` traps/`soldis`, `76/76` Oppressions, `8/9` taxes). Exposed `_worm_cohort_rock` 45s wave fracture (`Tuek` `kabort ring/need 0.04`) and `spicearb` CHOAM-crisis Tax #9 default -> both fixed in `8f659d6`.
- **#156 (`hark-afv`, `8f659d6`):** **WIN — Harkonnen Hegemony `g=6,963`** (`HEALTH OK`, `0` traps/`soldis`/`bstall`, `9/9` taxes, `99/99` `feyd` Oppressions, `0` Harkonnen worm deaths across `114` `wsafe`, `55` CHOAM lots / `19.3%`, `dstyle=Cerberus Pack`).
- **#157 (`hark-acs`, `8f659d6`):** **WIN — Harkonnen Hegemony `g=7,503`** (`HEALTH OK`, `0` traps/`soldis`/`bstall`, `10/10` taxes, `221/221` `cron` Oppressions, `0` Harkonnen worm deaths across `132` `wsafe`, `56` CHOAM lots / `18.5%`, `+721/d` end Solari, `dstyle=Cerberus Pack`).
- **#158 (`hark-fcv`, `8f659d6`):** **WIN — Harkonnen Hegemony `g=9,004` + solo-assassinated Fremen (`g=4,029.7`)** (`HEALTH OK`, `0` traps/`soldis`/`bstall`, `12/12` taxes, `165/165` `feyd` Oppressions, `120` CHOAM lots / `30.0%`, `+882/d` end Solari, `kabort=0`, `kstrike=2` paired-ops waves dropping Corrino `ImpBase` `100% -> 37%` & `30%`, `dstyle=Harpy Air-Siege`).

## Pending Live Verification

- **Corrino & non-core follow-up:**
  - Re-run `corrino-dom` / `corrino-gov` on `8f659d6` to verify `solcarry.py` Phase-0 rebuild, `8f659d6` worm/tax fixes, and `008c5cf..cb7eb9a` on Corrino; then watch `buy Invalid` bucket noise (`147–227`) and base-kill final-30% conversion.
- **Espionage & agent transfers (Steps 91–94, offline-checked only):**
  - **Step 94 (`opbuy`):** Restored offers (Atreides Cease Fire, Corrino EMP Bomb) appear once; optional cells preserve the 500-Intel launch reserve.
  - **Step 93 (Assassins):** Early training leaves Intel for unpaid cells + launch; last-cell defense diversion dispatches an available replacement below the `0.75` factor threshold.
  - **Step 92 (Rival postings / `asnskip`):** Pre-launch cell progress is credited in `asnskip`/`opatg`; multi-rival staffing does not stall Counter-Intel.
  - **Step 91 (`agmove dst`, Oppression storm legality, councilors):** Confirm Guild stops at its 1–2 agent target, Oppression skips storm-blocked villages, and Tessia/Piter/Cron+Feyd paths behave as intended.
- **Broader coverage & release gate:**
  - Verify all 4 wincons across non-core factions (Ecaz, Vernius, Fremen, Atreides, Smugglers) and multi-seed Domination/Hegemony (`revcompare.py`), followed by a human-vs-AI match.
