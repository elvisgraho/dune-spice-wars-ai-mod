# Current work

Behavior rules: [AI-POLICY.md](docs/AI-POLICY.md). Engine facts: [REVERSING.md](docs/REVERSING.md). Commands and log rows: [TESTBED.md](docs/TESTBED.md). Done items are deleted, not annotated; `git log` holds the history.

## Status

- **Step 78, goal-specific unit mixes and gear. Offline checks only.** Check
  `army-goals-78` for repeated Probe swaps in Meat grinder (#109), Unchained
  Cerberus counts (#110), first-slot Stealth Gear, and the balance of siege damage
  against front-line losses. A gear row alone cannot establish roster or queue state.
  - No `dcounter` rows appeared in #108–110. The shared air response remains
    unverified in play. Check `dpick.air` and counter gear against visible threats,
    including an alert during Siege and one after a previous alert expires.

- **Step 77, Harkonnen combat missions. Offline checks only.** At Aidur in #109,
  Harkonnen used Combat Drugs at g2794 and g2964. The last raider focus ended
  at g2804. Order 30813 continued until g3028. The log cannot establish whether
  anyone was fighting during the second cast.
  - Check `combat-missions-77` against repeat casts, time to finish pillaging and
    losses. Check `opcast inf` in field combinations and base assaults, especially
    near zone boundaries. No new match evidence yet.

- **Step 76, Harkonnen expansion and Office placement. Offline checks only.** In #108–110,
  seven accepted neutral raids targeted the first ranked Annex choice. Sadras (#109)
  had a 26-day Authority wait and `fz=1`. Six had `fz=0`. At Kultar (#110), the last
  quoted Annex cost was 150 at g1190. At g1200, 24.4 Authority and +7.8/day implied
  about 16 days of saving before reservations. The raid launched at g1210 and completed
  at g1288, starting 20 days of Devastated. These observations do not establish which
  alternative captures would have succeeded.
  - Check `raid why=pilllock`, later `sdone`, income and rival captures. Confirm long waits
    still allow Fear raids and that `fd` follows the selected target.
  - Check `esteer why=office`, first Office locations, `snap.mpn` and army recovery.
    The #110 dip around g4516 cannot be attributed to one building from snapshots alone.
  - [Growth plans](tools/rules/factions/research.py) and [Harkonnen rules](tools/rules/factions/harkonnen/)
    were separated in `e30f4c4` with both generated boot hashes unchanged.
    [Experiments](validation/experiments.jsonl) record the observations and tradeoffs.

- **Command consistency (after Step 34).** Match #70 had 50 overlapping eight-second
  `ArmyFight → ArmySiege → ArmyFight` or reverse triples from `focus.build_focus` alone.
  At Carthag the same defender (148238) was picked at g7022, g7028 and g7034 and released
  at g7026, g7030 and g7036. The structure damage correction only applied on sample ticks.
  Both siege estimates now share a correction between samples, and a favorable base assault
  rechecks the current defender during its initial hold. A finish race overrides the hold.
  At Sablulah, hunt, gather and escort all moved Corrino frigate 65405 during one contest.
  Local ring entry now takes precedence over waiting and the frigate respects its live order.
  Use `tools/ownership_report.py LOG --by-minute` to review reversals by writer and army.
- **Focused live checks.** Four minutes of `killplan` (`205ec44e2b`, before the final
  muster and defender refinements) reached g1762 with HEALTH OK and 0 invalid rows.
  18 accepted ring moves by 12 units had no gather move within eight seconds. The 15
  capture overlaps at g1428 were releases to main-base Defense at priority 100.
  Two Fremen attacks interrupted by phase-zero muster at g1190 and g1210 prompted
  the live approach check. A second four-minute run (`e3b428eeae`) reached g1790
  with HEALTH OK and 0 invalid rows. It had no such muster reversals. Neither run
  exercised the original Corrino frigate or main-base defender case.
- **Wounded units.** In each of those two runs one evacuee resumed attacking within
  five seconds, still 179 and 199 units from home respectively. Successful `drain`
  moves now share combat withdrawal protection until arrival or the 30-second limit.
  In a two-minute check (`f40c43958d`, g986, HEALTH OK, 0 invalid), none of the four
  evacuations was followed by an attack within eight seconds.
- **Overlapping fights.** Both reversals in that check came from Atreides 2135.
  At g66 a second fight interrupted its reposition, then the first fight sent it
  to the identical point half a second later. The two-second hold now extends to
  at most four seconds while the army is still walking to that point.
- **Step 35 (`719caac`, live-verified):** Match #70 closing fixes — Mode B Base #3 unblock during active `intervene` unless rival CHOAM is imminent (`>= 44%` / `<= 12d`), `bkill.py` unscheduled `gov` (`CN_LIMIT == 'charter'`) & `CHOAM_RIVAL` blocking fixes + `victory.py` damaged-base/Phase-3 regroup hold, `bkcamp/go.py` immediate `ks_bar` ring commit (`rsum >= kfl` & `rsarr <= 0` or `>= 90%`), `bkcamp/gohelper.py` urgent solo `BC_GO_URG_MIN_D = 0.50` when beating defenders (`Pm >= 1.15 * Da`), and `annex/focus.py` + `armyclaims.py` affordable neutral Special Region (`au >= 240`, `PHASE in (0, 3)`) preservation & claim exemption.
  - **Match #71 (`corrino-dom`, `719caac`, `20261227-180159-57576452-4191369a1d.log`):** **WIN — Corrino Hegemony at `g=9,004` (`blk=0`) + DOUBLE solo main-base kills** (`Harkonnen` `Carthag` destroyed `g=5,223`; `Atreides` `Arrakeen` destroyed `g=7,861`; `HEALTH OK`, 0 invalid rows). `0` target-switching thrash, `0` ring aborts (`kstrike 6 / kabort 0`), `31/37` (`84%`) rotation survival, `33/33` (`100%`) worm survival, `12/15` Annexes, `16` structs, `28` armies, `31.0%` CHOAM.
  - **Match #72 (`corrino-fev`, `719caac`, random seed, `20261227-182014-9ed59771-dfb35e0e81.log`):** Loss — Vernius Hegemony at `g=6,930` (`HEALTH OK`, 0 invalid rows). Corrino stopped Fremen Economy (`111` `block`, `131` lots, `26.9%`), kept `soln` min `+16/d` (0 negative snaps), `10/11` Annexes, `11` total removals, `90/91` worm survival, `0` diplomacy consistency faults, and reached `27,893` Hegemony (+43/d, ETA 8d), but stalled 10 min in Fremen `muster` (`P=774k vs D=1,160k..1,473k`, no `go`) and only spotted Vernius as leader at `g=6,820` (110 s before finish).
- **Step 36 (`7758845`, live-verified):** Match #72 fixes — `bkill.py` endgame Hegemony overtake (`otr <= 15d` / `hb1 >= 27k`) & `NEAR_HOLD` hold hysteresis/90 s cap, `frontcap.py` `nw == 2` cold-war `V_TGT2` unblock (`bkd <= 25d`, `mp >= 2.0 * ep`) + `pairs.py` Phase-1 muster stall bypass, `ballotviews.py` `_judge_congress` contender penalty (`-15` for `V_TGT2`/`RIVAL`/`<= 35d`/`>= 24k`), `bkcamp/phase.py` impossible solo `ph=1` muster breakout (`1 -> 0`), `goals.py` + `annex/focus.py` `afncnd >= 3` `nocand` rotation (`au >= 240`), and `bkcamp/muster.py` + `orphan.py` stale old-leader `footann` guard.
  - **Match #73 (`corrino-fev`, `7758845`, random seed, `20261227-191115-ff366f68-3bb972f650.log`):** Loss — Fremen Economy at `g=6,432` (`HEALTH OK`, 0 invalid rows). Verified Step 36 `afocus why=nocand` (`1`, `gfx done 1`), `0` diplomacy consistency faults, `9/10` Annexes, `24/28` Pillages, only `11` removals, `41` CHOAM `block` buys; exposed a severe **Water collapse (`water=4`)** + early `soln=-170` dip that starved cross-map supply reach (`Tabr` stuck in Phase 0 for 48 samples) and CHOAM blocking budget (`45` `budget` skips, `13.3%` share).
- **Step 37 (`1399a9f`, live-verified):** Match #73 fixes — `wdem.py` busy-village `WBUSY` `DewCollector` boost (`n == 0` & `emptySlots > 0`), `econ_guard.py` + `build.py` Water-floor (`watn < 10`) turret/filler guard, `chbudget.py` + `choam.py` `crit_now` `CH_KEEP_SOL = 0` emergency block + `chstake.py` `max(sol_net, solari_carry)` exemption, `spicearb.py` harvester-recall `tfloor` cushion (`sol < 400`, `sol_net < -50`, `rem > 3d`), `bkcamp/phase.py` forward-base solo `0 -> 1` floor (`550k` when `Pm >= 1.5 * Da` & `dist(stg, be) <= 300`), and `shipbrain/abilities.py` Phase-0 `gfar > 0.35 * P` forward Airfield/relay bias.
  - **Match #74 (`corrino-fev`, `1399a9f`, random seed, `20261227-194821-b5e65011-482a4baa19.log`):** Loss — Fremen Hegemony at `g=6,446` (`HEALTH OK`, 0 invalid rows). Step 37 verified PASS on Water (`water=12` vs `4`), **`0` CHOAM `path` skips** (vs `29`), Economy stopped, `15` structs (`8/9` Annexes), `afocus why=nocand` (`4x`), `0` worm deaths, only `11` removals, `0` diplomacy consistency faults, `0` `bstall`. Exposed rapid `deny <-> intervene <-> disrupt` oscillation (`13` level flips `48m–98m`, dropping `intervene -> disrupt` within 1 min on `80m/86m/90m/97m`, leaving only `7` ticks in `intervene` and `0` phase changes).
- **Step 38 (offline only).** In Match #74, the Governor forecast skipped the vote check for
  non-mod seats. At council 7 Fremen had a 400 Influence cap and no vote income against 808
  combined usable votes. The AI now assesses all challengers before choosing objectives,
  keeps ballot denial during military intervention, and checks surplus bids for feasibility.
  The Ecaz and Fremen base retries at g5200 and g5850 followed expired cooldowns. Both
  returned to village pressure within 40 seconds. Retries now check arrival supply and partner
  power. In a future match, check `vplan res=unreachable`, uninterrupted village
  captures and whether new footholds reopen assaults. Watch for split votes and late retries.
- **Step 39 (offline only).** In Match #73 at g6336, Fremen held 636 of 1,281 shares.
  The engine allowed the five-share winning purchase while the forecast reported `lim=cd`.
  The forecast now recognizes a legal one-lot majority immediately. With 32 shares open,
  buying 28 would have left four. The AI checks live rival purchases before ordinary bids
  and attempts that full block when affordable. Urgent assaults now carry the same minimum
  power from muster through launch and re-arm, including the margin over defending troops.
  In a future match, check `choam lim=now`, `chbuy m=block` sizes and urgent phase transitions.
- **Step 40 (live-verified in Match #75).** A blocked retreat destination could set the best score before
  the slot check and exclude all farther refuges. Retreat and stranded-army recovery now share
  the corrected selection. Movement checks recognize snapped ground destinations. Rally,
  staging and recovery verify that a Patrol kept the army after creation. A failed forward
  shuttle now allows a ground route when the army can supply it.
  - **Match #75 (`corrino-fev`, `5573bdb`, random seed, `20261228-073826-ac551f32-3e7481b952.log`):** Loss — Fremen Hegemony at `g=6,002` (`HEALTH OK`, 0 invalid rows). Verified Step 38 ballot denial during `intervene`, Step 40 `strand` (`13/13` ok), `vret` (`21/21` clean), `rally` (`14` clean), `shdrop` ground fallback (`1` clean), and `ownership_report` (`capconflict=0`, `reversal=6`). Exposed 5 fundamentals: (1) `res=unreachable` ↔ `disrupt:1` Catch-22 after capturing Sadmara (`356u`), (2) `1,040 s` `disrupt:1` Authority stall trying to Annex instead of Liberate, (3) 41-min neutral Annex stall (`_build_vsup_1hop` multi-hop own-territory lockout + pillage-inflated `c=500` `afocus` trap), (4) 62-min Base #2 delay (`g=5,308`), (5) premature 2nd-front war on Ecaz + 1 post-`wsafe` worm death.
- **Step 41 (`2412dac`, live-verified in Match #76):**
  - `bkcamp/numbers.py` + `vplan_eval.py`: Break `res=unreachable` ↔ `disrupt:1` Catch-22 by retrying `intervene:2` when `ndland(fac, be) <= BC_DROP_MAX_LB + BC_ARR_RING` (`550u`) on a `>= 30u` foothold gain or `180 s` cooldown (`VK_UNR_D`/`VK_UNR_DT`).
  - `bkcamp/capkeep.py` + `bkcamp/orphan.py`: Prefer 0-Authority `Liberate` over stalling on unaffordable `footann` (`au < cost`) on consensus-leader villages during `disrupt:1`.
  - `vplan_eval.py`: Defer promoting `V_TGT2` (`t2r=ally`) during `disrupt:1` when `c2` is actively at war with the #1 leader and not overtaking them.
  - `worm.py`: `WORM_LINGER_T = 12.0` post-`wsafe` rock hold respected by `build_wormheld` so `bkcamp` doesn't send fleeing armies straight back onto an active worm.
  - `annex/supplyblock.py`: Own-territory BFS in `_build_vsup_1hop` so armies standing inside contiguous own territory get border-leg supply credit instead of failing `trippick` 2–3 hops back.
  - `annex/focus.py`: `build_neut_infl_unaff` demotes unaffordable pillage-inflated non-Special neutrals (`c >= 420` or `c > au + 120`) whenever a cheaper candidate exists (lowest-cost fallback prevents deadlock).
  - `deploybase.py`: Lower Main Base #2 (`mb_cnt < 2`) Solari reservation triggers (`sol >= 700`, `sol_net >= 15` Mode A / `5` Mode B) while keeping Base #3 and emergency yields intact.
  - **Match #76 (`corrino-afv`, `2412dac`, random seed, `20261228-080835-e30fa42d-d3dd435d71.log`):** Loss — Fremen Hegemony at `g=6,075` (`HEALTH OK`, 0 invalid rows, 0 `bstall`). Step 41 verified PASS on Main Base #2 (`g=2,922`, **39 min earlier** than Match #75), `soldis=0`, `c.ours/ours=0`, `0` post-`wsafe` worm deaths (`166` `wflee`/`145` `wsafe`), `10/11` Annexes (`gfx nocand` `23 -> 4`), 0-Authority `Liberate` (`8x`), `V_TGT2` ally-defer (`g=5090`), and `intervene:2` (`39` rows, Phase 2 at Tabr `842k` power). Exposed 4 fundamentals: (1) `sdrop.py` burned last `MSupplyDrop` on `foot` right before Phase 2, causing `logcheck` `logabort` at `256u`, (2) `RenegadeBase` `Dismantle` + `join.py` (`sgo`) stole all 21 Tabr strike units during Phase 3 Regroup (11 dead, `P 863k -> 193k`), (3) `16/43` combat deaths from deep-desert Supply starvation, (4) `tradegoods.py` burned `406` Influence in War-surcharge trade fees on tiny Intel deals.
- **Step 42 (`758c534`, live-verified in Match #77):**
  - `join.py` + `armyclaims.py`: Block `RenegadeBase`/`Dismantle`, `PillageSietch`, and non-leader neutral siege top-ups (`sgo`) & campaign-army claims during active `intervene:2` (`PLAN_LEVEL >= 2`, including Phase 3 Regroup).
  - `sdrop.py` + `bkcamp/logcheck.py`: Preserve the last held `MSupplyDrop` on `why=foot` when a ready `intervene:2` stack needs it for `nd > BC_DEEP_LOG_D`; allow border-band (`<= 300u`) march when `>= 70%` of combat units have sufficient `maxSupply`, and extend logistics hold to `120 s` while a forward Airfield `<= BC_DEEP_AF_D` is under construction.
  - `heal/supfloor.py` (new, 143 lines) + `heal/retreat.py` + `heal/picks.py`: Off-land return-walk supply-floor withdrawal (`max(20, land_dist * SUP_WALK + 18)`) when no friendly Supply Drop is active (exempting imminent-kill `< 25%` HP base pushes).
  - `tradegoods.py`: Skip at-war partners (`areAtWar`) on routine goods swaps to avoid `105–150` Influence War-surcharge fees.
  - `annex/focus.py`: Move `_launched` protection above `afncnd >= 3` stale-focus drop.
  - Added 4th enemy roster `testbed/scenarios/corrino-hse.json` (Harkonnen, Smugglers, Corrino, Ecaz; random seed).
  - **Match #77 (`corrino-hse`, `758c534`, random seed, `20261228-084613-8ce8ed45-4363ffb36f.log`):** **WIN — Corrino Hegemony at `g=8,785` (`blk=0`)** (`HEALTH OK`, 0 invalid rows). Step 42 verified PASS on Supply starvation (`16 -> 1` death, `-94%`), `tradegoods.py` (`0` war-surcharge trades), `join.py`/`armyclaims.py` (`0` `RenegadeBase`/`Dismantle` grabs during `intervene:2`), `logcheck.py` (`0` `logabort`), Main Base #2 (`g=2,001`, 33 min), `0` negative Water snaps, `0` `soldis`, `22/22` worm survival, `3` Spice Refineries (`223/d`), `29%` CHOAM. Exposed 2 siege-conversion bugs that kept `Tuek` at `99%` HP across 4 Phase-2 windows: (1) `heal/supfloor.py` fired at `50–73%` supply before `sdrop.py` reached its `35%/45%` trigger and cancelled `15` winning Phase-5 village sieges (`5` Annexes, `8` Pillages), (2) `bkcamp/capkeep.py` `_emit_fh_occ_hold` released `phase 1 -> 2` while `occhold` still pinned all 16 units on `Zayur` (`105 s` -> `kabort`), plus `5x` late-game `afocus drop/late` thrashing.
- **Step 43 (`1faf323`, live-verified in Match #78):**
  - `heal/supfloor.py`: Relax supply-floor withdrawal to emergency-only `SUP_FLOOR_MIN` (`20.0`) when a ready held/locked `MSupplyDrop` (`DROP_HELD`/`DROP_CAMP`/`DROP_LOCK`) covers the engagement, when actively occupying a village (`occupationAction != null`), or in crushing (`raw >= 2.0`) village sieges — letting `sdrop.py` cast at `35%/45%` and winning Annexes/Pillages finish while keeping full return-walk protection for unprotected deep-desert stacks.
  - `bkcamp/capkeep.py` + `bkcamp/orphan.py`: Move `_emit_fh_occ_hold` to `orphan.py` (`capkeep.py` shrank to 1,249 lines) and gate `Liberate` Phase `1 -> 2` release on `_build_occ_uncontested` so `bkcamp` never enters Phase 2 while `occhold` is still pinning the stack.
  - `annex/focus.py`: Add `AFOC_LATE_HOLD = 120.0` hysteresis on `drop/late` and `AFOC_STALE_T = 360.0` / `AFOC_SKIP_CD = 300.0` rotation for unlaunched stale focus targets.
  - **Match #78 (`corrino-fev`, `1faf323`, random seed, `20261228-091438-0de9607f-9569be544d.log`):** **Fremen SOLO-DESTROYED (`Tabr 100% -> 0%`, `g=5,261`) in 1 uninterrupted Phase-2 assault** (`HEALTH OK`, 0 invalid rows; paused at `g=6,002.45` by vanilla engine Council #10 `Politics.checkResolutionDecisions` loop, no faction near win). Step 43 verified PASS across the board: `supfloor` (`0` interference on `Tabr`, only `4` `Supply` deaths match-wide), `4` clean `sdrop` `basekill` casts on `Tabr`, `0` `kabort`, `13/13` (`100%`) rotation survival, `0` `afocus` `drop/late` thrash, `0` war-fee trades, `0` negative Water snaps (`min 8.54`), `0` `soldis`, forward Main Base #2 (`g=3,901`), clean pivot onto #1 Ecaz (`g=5,360`) alongside wartime ally Vernius.
- **Step 44 (offline only).** Siege retries, losses and supply failures now belong to the faction
  that attempted the siege. Focus protection checks that faction's active Annex orders. The Annex
  draw excludes losing Peaceful Annexation races and unaffordable autonomous targets after a swap.
  A single payable choice can wake the gauge. Army claims and pillage protection read the final ranking.
  In a future match, check contested villages for cross-faction retry blocks, `arace w=0` followed by
  launches before the rival deadline, and `aswap` followed by `MissingResources`. Compare completed
  Annexes and army losses, including missed opportunities when the rival cancels.
- **Step 45 (offline only).** Siege estimates use weapons in range and the health and armor of
  the exposed force. A timed Defense Breach only raises the loss allowance if the estimated
  kill fits before expiry. Groups engage defenders in arrival order outside finish races.
  Campaigns recheck war status, base and timing before relying on another faction's wave.
  Observed partner support needs evidence of local engagement or approach. Visible attacks
  headed home retain full weight even if the attacker faces another war. In a future match,
  compare `fgrp` kill times with defender deaths, assault losses and completed base kills.
  Watch for delayed attacks when a partner stages outside vision or the front line briefly
  moves out of range.
- **Step 46 (live-verified in Match #79).** Marching armies judge local strength from eligible joiners and
  troops committed to the same enemy. Repeat sightings now fill only the remaining gap to
  `STRIKE_TO`. Group targets expire five seconds after their last confirmed assignment,
  even if the siege order disappeared.
  - **Match #79 (`corrino-fev`, `04da32b`, random seed, `20261228-140012-fdcf3b77-a35f4e630a.log`):** Loss — Fremen Hegemony at `g=6,752` (`HEALTH OK`, 0 invalid rows, 0 `bstall`). Steps 44–46 verified clean (`NotEnoughArmies` = 1 at `g=21.5`, `fgrp` firepower/armor estimate clean, `focus_pref` expiry clean, `capconflict=0`, `soldis=0`, `98.9%` worm survival). Exposed 5 general fundamentals: (1) Phase-0 `DS_P0_KEEP = 150` let `MSupplyDrop` drain Intel to `1–13` so Corrino never saved for `MDefenseSabotage`, stalling Tabr in Phase 0 for 1,500 s, (2) `afocus` locked on `space|fc`-blocked enemy `Nunwaz` for 625 s while hoarding 348–399 Authority, (3) `frontcap.py` `FC_CONSOL_INF_BUF` + `bkrv` veto blocked trucing non-imminent Vernius (`pw=832k`), forcing a 3,500 s two-front war, (4) `supfloor` aborted 2 opening neutral Annexes (`Adwahad`, `Arndah`) at `raw=100`, (5) `WaterSellersContacts` (`CraftsWorkshop`) was researched 16th (`p=0` for 65 min despite owning Special Regions since `g=1,650`).
- **Step 47 (`20d142b`, live-verified in Match #80):**
  - `opsbrain/buying.py`: Raise Phase-0 Intel reserve past `DS_P0_KEEP (150)` to full `MDefenseSabotage` cost when `PLAN_LEVEL >= 2`, `ILandsraad >= 2`, and `REAL_ETA <= 35d` or `P_POST >= 0.50 * D_SHARED` (`k_p0_ds`), blocking 100-Intel drains until `MDefenseSabotage` is bought.
  - `bkcamp/gohelper.py`: Relax `pot_bar` (Phase `0 -> 1` muster entry only, keeping `0.70 * D_eff` on `kill_bar`) down to `max(0.55 * D_eff, 1.25 * Da, 520k)` when solo `Pm >= 1.25 * Da` and `>= 520k` so Phase 1 `KIT_WANT` activates cleanly.
  - `frontcap.py`: During active leader campaign (`PLAN_LEVEL >= 1`), relax `FC_CONSOL_INF_BUF` (`30 -> 10`) and allow trucing distant `bkrv` secondary enemies (`REAL_ETA > 40d`) while keeping imminent-threat vetoes intact.
  - `annex/focus.py` + `goals.py`: Rotate unlaunched stale focuses (`fage >= 360 s`, including `space|fc`-blocked enemy villages) on both gated and full scans with `AFOC_SKIP_CD`, and skip `gfx st=nocand` / `afncnd` increment when `_active_annex` is running on `tgt`.
  - `heal/supfloor.py`: Lower emergency-only floor from `20.0` to `SUP_FLOOR_CAP = 8.0` for active village occupations and crushing (`raw >= 2.0`) village sieges so opening neutral Annexes finish cleanly.
  - `research/producers.py`: Raise `PASSIVE_OWNED_PRIO` (`49 -> 52.5`, `PASSIVE_OWNED_VAL = 60.0`) and boost `WaterSellersContacts` (`CraftsWorkshop`) as soon as a Special Region is owned.
  - **Match #80 (`corrino-afv`, `20d142b`, random seed, `20261228-142907-56f7e66b-9efbdc0fa8.log`):** Loss — Fremen Economy (CHOAM) at `g=5,904` (`HEALTH OK`, 0 invalid rows). Step 47 verified PASS across the board: `k_p0_ds` bought `MDefenseSabotage` by `g=3,980` (`0` `kitwait`), `pot_bar` unlocked Tabr Phase 1 at `g=4,900`, `frontcap` truced Vernius in `1.92 s` (`g=5,079 -> g=5,081`), `afocus` `nocand 2`, `vheg.p` hit `3,120` (#1 in lobby), only `1` `Supply` death, `0` worm deaths, `0` `soldis`. Exposed 1 critical P0 bug in `heal/supfloor.py`: neutral village fights have `raw == 1.0 < 2.0`, so `_wz_crushing_village_siege` never fired on neutral Annexes/Pillages (`10` Annex + `8` Pillage cancels, delaying Special Region `Sab-lon` 40 min and starving mid-game Spice/Solari).
- **Step 48 (`1dbc49a`, live-verified in Match #81):**
  - `heal/supfloor.py`: Treat neutral village sieges (`v.owner == null`, `raw >= 0.99`) as `wz_em = True` (`SUP_FLOOR_CAP = 8.0`) in `_wz_crushing_village_siege` while keeping `raw >= 2.0` for enemy-owned villages.
  - `research/producers.py`: Remove `fuel_ready` clear of `PASSIVE` (`K_WORKSHOP`) in `_emit_passive_pass` so imminent Special Regions stay in the candidate pool.
  - `chbudget.py`: Keep `CH_BLOCK_DRIBBLE_KEEP = 150.0` Solari operational floor on 1-share dribbles (`sol < 2.8 * sharePrice`) while keeping `b_keep = 0.0` for multi-share buys and immediate `deny > 0` blocks.
  - `bkcamp/orphan.py`: Preserve nearly-affordable `intervene:2` footholds (`au >= 0.70 * cost`) for Annex instead of immediately liberating them.
  - **Match #81 (`corrino-hse`, `1dbc49a`, random seed, `20261228-150347-87f14509-765aebe4b8.log`):** **WIN — Corrino Hegemony at `g=7,914` (`blk=0`)** (`HEALTH OK`, 0 invalid rows, **14.5 min faster** than Match #77 with all 3 Insane rivals alive). Step 48 verified PASS across the board: `0` neutral `supfloor` cancels (down from `18`), only `1` `Supply` death, `WaterSellersContacts` finished at `g=2,007` (`vheg.p = 4,320` #1 in lobby), `0` 1-share CHOAM dribbles (`22.5%` CHOAM), `0` `soldis`, `0` footholds discarded, `0` `kabort`, `0` `capconflict`, `0` worm deaths (`68` `wflee`), Base #2 at `g=2,283`, `49` completed Military orders, `Carthag` hit `100% -> 67%`, clean `accelerate` closeout.
  - **Match #82 (`corrino-dom`, `c21acb1`, `20261228-153103-04f7f7d5-1406203e1f.log`):** **WIN — Corrino Hegemony at `g=8,716` (`blk=0`) + DOUBLE SOLO BASE-KILL** (`Harkonnen Carthag g=4,323`; `Smugglers Tuek g=6,822`, `84.7%` in one wave; `HEALTH OK`, 0 invalid rows). All 3 Main Bases deployed (Base #2 `g=1,861`, forward Base #3 `g=5,014`), `vheg.p = 5,040` vs Atreides `2,879`, `40.27%` CHOAM, `+1,580/d` Solari (`0` `soldis`), `0` negative Water snaps (`min 5.9`), `0` healthy-supply neutral `supfloor` cancels, `CH_BLOCK_DRIBBLE_KEEP = 150` held (`minPost 150`), `0` `kabort`, `59/70` (`84.3%`) rotation survival, `81/82` (`98.8%`) worm survival. Remaining P1 note: 9 of 12 Supply deaths occurred in one 27 s cluster (`g=5,728–5,755`) during cancelled `Resupply` orders to `ImpBase`.
- **Step 49 (Wave 1 refactor — verified offline):**
  - `orders.py`: Extended `build_order_keep` to protect `RESUPPLY`, `DEFENSE`, and `PATROL` orders (`n0 >= 2`, `left >= 1`, `ph in [PREPARATION, ACTION)`) via `_unlink_army`, preventing whole-batch `Resupply` cancels on a single death (Match #82's 9-unit Supply wipe).
  - `reserve.py` + `tools/behave.py`: Added periodic `build_sres_scrub` (`SRES_SCRUB_T = 30 s`) evicting orphaned vanilla `ERRStructureBuilding` reservations (dead/lost structure, already built, CDB `factionLimit >= 1` reached like `SpacingGuildBranch`, or stale `>= 240 s` without active `rwait`), fixing the 500–1,000 Solari ghost-`sres` leak from Matches #79–#80.
  - `bscore.py` (new) + `econ_util.py` (new) + `tools/behave.py` + 9 scoring modules: Flattened the 9-layer nested `$HScoring.getBuildingStructureScore` wrapper chain into a single flat sibling dispatcher (slashing peak stack away from `CHAIN_BUDGET = 160 KB`), broke macro circular deferred imports, and shrank `build.py` (`1,256`) and `econ.py` (`1,267`).
  - `frontcap.py` + `pairs.py`: Shared `aimod_consol_buf(fac)` so `pairs.py` uses `FC_CONSOL_CAMP_BUF (10.0)` instead of hardcoded `+30.0`.
  - `opsbrain/buying.py`: Exempted the first `MSupplyDrop` (`0` held/started) from `k_p0_ds` when `ndland > BC_DEEP_LOG_D`, breaking the Phase-0 deep-desert catch-22.
  - `bkstate.py` + `bkcamp/raze.py` + `strike.py` + `opsbrain/asnrace.py`: Fixed `'bcmo'` (`MARCH_OUT -> 'bcmout'`), `'bcds'` (`raze`/`strike` throttle -> `'bcdr_t'`), `'rep_sc'` (`_pair_map`), completed `REBIND_RESET` with side-channel keys, and added import-time `_assert_unique_keys()`.
- **Step 50 (Wave 2 refactor — verified offline):**
  - `supply.py` (new, 338 lines) + `heal/supfloor.py` + `heal/retreat.py` + `heal/picks.py` + `bkcamp/logcheck.py` + `worm.py`: Unified supply/survival single-source-of-truth helpers (`aimod_nodrain_dist` honoring allied & Corrino truce-456 no-drain zones and ignoring dead/`InfiltrationCell` structures, `aimod_drop_state` enum `0..3`, `aimod_is_doomed` deleting 3 copy-pasted `DRY_DEATH_D` blocks, `build_worm_starving` distance-aware rock release, and ring/return-aligned border-band `logcheck`). Shrank `heal/retreat.py` (`1,287`), `heal/supfloor.py` (`219`), `heal/picks.py` (`1,154`), and `worm.py` (`1,278`).
  - `annex/scoring.py` + `annex/powerdrop.py` + `annex/focus.py`: Reordered Annex pipeline to filter-first (hard filters `areach`, `tension`/`dmz`, `retry`/`stuck`, `pdrop` run strictly before `afocus`/`goalw`), restricted `powerdrop` exemption to external `rev > 0` goals & `spv` only, and pre-filtered `Dismantle` (`RenegadeBase`) during `PLAN_LEVEL >= 2`.
  - `commands.py` + `micro.py` + `deployunits.py` + `shipbrain/survival.py` + `shipbrain/abilities.py` + `bkcamp/raze.py`: Added unified Per-Army Command Lease (`aimod_cmd_lease` / `aimod_cmd_lease_held`, priority bands `EMERG 100 > WITHDRAW/SHIP_SURV 80 > FOCUS 60 > MISSION 50 > STAGING/ESCORT 30 > VANILLA 20`), stopping frigate kite ↔ escort ping-pong, `deployunits` overriding `Resupply`/withdrawals, and `bkcamp/raze` overwriting in-flight `focus:ArmyFight`.
- **Step 51 (`015282b`, live-verified in Matches #83–#84):**
  - `contender.py` (new, 177 lines) + `peace.py` + `frontcap.py` + `bkill.py`: Unified contender/recent-target/active-battle veto (`aimod_contender_veto(fac, peer, mode)`) across `PK_TRUCE`, `PK_CONSOL`, and incoming truce offers (closing the `peace.py` incoming leak on `REAL_ETA <= 75d`, `PREV_TGT`/`V_STALL_SKIP`, and active battle within `250u`); shrank `bkill.py` (`1,168`) and `frontcap.py` (`463`).
  - `reputation.py` + `peace.py` + `tradegoods.py`: Added 100% FoW-safe anti-deception primitives `build_real_war_ally` (observable war activity / fresh-war grace before `ST_PARTNER` auto-confirm & `1.6x` trade boost) and `build_border_staged` (fog-visible border staging warning vetoing auto-truces and resource funding).
  - `opsbrain/asnrace.py`: Relaxed `ASN_SOL_MIN` (`1400 -> 900`) and `sol - sres` (`1200 -> 700`) when primary `bkl` is deep-desert unreachable (`VK_UNR_B` or `nodrain_dist > 450u` in Phase 0) for faster Assassination pivot.
  - `bkcamp/capkeep.py` + `bkcamp/orphan.py`: Replaced implicit `_occ_unc_fid` side-channel with lazy-cached `get_occ_uncontested_fid` and aligned threat scan radius with `occhold`'s dynamic incoming relief horizon (up to `600u`).
  - `vplan_eval.py`: Gated non-at-war `V_TGT2` admission through `helpers['front_budget']` (unless `<= 15d` crisis), preventing zombie `ST_LEADER` targets.
  - `councilobj.py`: Changed `inf_reserve` to additive `min(CN_RESERVE + WAR_RESERVE, 0.85 * inf_cap)` when both are active so council ballots don't drain leader war-declaration Influence.
  - `stratlevers.py`: Trimmed hot-path `isInSupplyRange` (`1.41M` calls/match) with `noscan` fast-exit and deduplicated map lookups.
  - **Match #83 (`corrino-fev`, `015282b`, random seed, `20261228-171148-09fe9de1-3dde5114b5.log`):** **WIN — Corrino Hegemony at `g=7,504` (`blk=0`)** (`HEALTH OK`, 0 invalid rows — first win on `corrino-fev`, beating Fremen/Ecaz/Vernius straight-up!). Every Wave 1–3 refactor verified PASS live: `vheg.p = 6,456` (>2.3x every rival), Water `min 10.8 / end 67.6`, `0` `soldis`, Base #2 `g=2,016`, `0` stuck `sres=500/1000` (`build_sres_scrub` fired cleanly at `0.59 us/call`), `Resupply` `okeep` fired `5x` (`0` batch-cancel Supply wipes), `0` `gfx nocand` (`10/12` Annexes ok), `0` neutral Annex `supfloor` cancels, `0` `C_Frigate` kite↔escort reversals, `0` worm deaths after flee, `0` `kabort`, `0` diplomacy consistency faults, and `isInSupplyRange` net mod CPU cut ~67%.
  - **Match #84 (`corrino-afv`, `015282b`, random seed, `20261228-172759-61152639-90cd1da341.log`):** Loss — Vernius Hegemony at `g=5,938` (`HEALTH OK`, 0 invalid rows, only `10` removals, `0` worm deaths, `0` stuck `sres`, `c.ours/ours=8`, `c.ours/van=10`, `reversals=37` vs 508–2,139 vanilla, `ignored.deployunits=0`). Surfaced 4 minor polish items (fixed in Step 52): `disrupt:1` unconditional Authority bypass in `orphan.py`, `goals.py` `gfx nocand` on empty post-filter `scores`, `deployunits.py` `LEASE_MISSION`, and `asnskip` primary-leader preservation.
- **Step 52 (`e3cb6d2`, live-verified in Match #85):**
  - `bkcamp/orphan.py`: Unconditional Authority bypass in `_emit_bait_free_pay` when `ffo == ld && PLAN_LEVEL == 1` (`disrupt:1`).
  - `goals.py`: Count valid post-filter `scores > 0` at `gw_none` and skip `gfx st=nocand` / `afncnd` increment on empty blocked scans (`cnt <= 0`).
  - `deployunits.py`: Guard `LEASE_MISSION (50)` instead of `LEASE_FOCUS (60)`.
  - `opsbrain/asnrace.py`: Preserve highest-priority (`t1`) rejected target in `asnskip` instead of overwriting with `t2..t5`.
  - **Match #85 (`corrino-afv`, `e3cb6d2`, random seed, `20261228-180111-8f61d8bf-49bfa93b6c.log`):** Loss — Fremen Hegemony at `g=6,831` after Corrino **solo-destroyed Atreides (`Arrakeen` `97%` in one wave, `g=4,825`)** (`HEALTH OK`, 0 invalid rows). Verified Step 52 PASS: `gfx nocand` dropped `18 -> 2`, **`34/34` (`100%`) rotation survival (`dead 0`)**, **`30/30` (`100%`) worm survival (`order gone 0`)**, only **`7` order cancels all match** (`20` ok / `7` cancel), and clean Vernius consolidation truce (`g=5,260`).
- **Step 53 (offline only).** Capture mode prefers affordable villages and free leader Liberates.
  When only a stepping-stone route remains, it checks for a direct capture every 30 game seconds.
  Village attacks and escorts now use the village supply check even when the village is the campaign
  target. Support stays on the agreed village through combat. Coalition strength reports expire
  on the next pass and reinforcement estimates require a current claim.
  Both default boots passed `bcheck` (744 functions, 588,923 ops each), as did the pinned
  `lardah` build on `hlboot.dat`. The three changed modules passed `namecheck`. No match run.
  Check `cmode` against `footx` cost refusals and `footgo` against `mskip` and `footcap.jc`
  when evaluating a future match.
- **Step 54 (offline only).** In archived Match #85, Fremen had a two-day Hegemony forecast
  at `g=6740`. Corrino then spent 2,037 Solari on a stake and 2,763 on a block, reaching
  494 of 1,772 shares. The army bonus required 532. The AI now pauses slow market spending
  near a rival Hegemony or Governor finish, preserving immediate bonuses, wins and urgent blocks.
  Corrino can finish strict bonus thresholds with a partial lot. Available final lots use
  the buyer's quote without future income or price impact. Routine wartime blocks preserve
  the cash floor after payment. Check `chbuy.why=deadline` against `bthreat` in future logs.
  Both boots passed `bcheck` (744 appended functions, 589,041 ops each, zero issues).
  All three changed modules passed `namecheck`. No match run.
- **Step 55 (offline only).** In archived Match #85, Corrino reported zero free responders
  for Za-ron at `g=6760` and `6800` with eight and nine armies excluded by claims. At
  `g=6810`, Fremen had 28,336 Hegemony and the village was worth an estimated 1,800.
  The hunt now treats a visible winning Annex like a home defense, including eligible units
  on Resupply and parity at Regroup. Existing capture and main-base assignments stay protected.
  Each responder must fit the occupation clock. Chase redirection uses the same trip checks
  and preserves the original chase target's faction after evaluating other sieges.
  Watch `hunt` rejections (`cl`, `lt`, `cm`) and whether `engage` and `ring` arrive before capture.
  Both boots passed `bcheck` (744 appended functions, 589,507 ops each) and so did the
  `corrino-afv` build on `hlboot.dat`. All three modules passed `namecheck`. No match run.
- **Step 56 (`4b5c25d`, live-verified in Matches #86–#87).** In archived Match #85, Corrino picked Ayn-nun at `g=5670`
  with no target (`nogroup`). At `g=5740` and `5750` it picked a Renegades chase with
  124,300 mobile power against a launch requirement above 357,000. The hunt now checks
  mobile strength before replacing a better option, confirms a visible target before
  committing to a contest or redirecting a chase, and bases pursuit and retreat on
  remaining units after group splits and supply releases.
  - **Match #86 (`corrino-afv`, `4b5c25d`, random seed, `20261228-193718-4e82f0e9-32b200355e.log`):** **WIN — Corrino Hegemony at `g=8,254` (`blk=0`) + DOUBLE SOLO BASE-KILL** (`Fremen Tabr g=5,687`, `98.7%` in one wave; `Atreides Arrakeen g=6,915`, `79.9%` in Wave 2; `HEALTH OK`, 0 invalid rows — first win on `corrino-afv`, conquering all 4 enemy rosters!). `0` `kabort`, `26/26` (`100%`) worm survival, `gfx nocand 1`, only `27` removals across 137.5 min.
  - **Match #87 (`corrino-fev`, `4b5c25d`, random seed, `20261228-195637-6bb5e017-e07171c1cb.log`):** Loss — Fremen Hegemony at `g=7,057` (`HEALTH OK`, 0 invalid rows, `0` `bstall`, `0` stuck `sres`, `0` `soldis`, `0` villages lost, `23/23` worm survival, `2` Supply deaths, `c.ours/ours=2`, `reversal=19` vs Fremen `2,330`, `capconflict=0`). Steps 54–56 verified cleanly (`chbuy why=war` 13, `deadline` 19; `hunt` 12 starts / 10 engages / 23 `nogo`). Exposed 4 bugs fixed in Step 57: (1) `hegfinish.py` counted Ecaz's neutral `Ecaz_Sanctuary` villages as 1-day Annexes, fabricating `fin=1..3d` (`imm=1`) for 37 in-game days (`g=5,910–7,040`), (2) `vplan_eval.py` suppressed close #2 Fremen as `t2r=ally` for all 18 ticks, (3) `goals.py` omitted `_gated` before `gfx nocand` (`12` false positives), (4) zero hysteresis on `victory.py` `disrupt -> intervene` `press` re-entry + voluntary truce-break on unreachable Ecaz (`g=3,940`).
- **Step 57 (`6aee07b`, live-verified in Match #88):**
  - `hegfinish.py`: Exclude `Ecaz_Sanctuary` villages when scanning for `Ecaz` in `_scan_captures`, and apply public capture-inactivity damping (`VH_PUB_IDLE_SPAN = 20.0`, `VH_PUB_IDLE_MAX = 0.75`) when `lq == 0` and `idle >= 15d`.
  - `vplan_eval.py`: Exempt close #2 threats (`c2_eta <= 15d` or `heg >= 27,000`) from `lvl == 1` ally deferral (`_emit_ally_defer`).
  - `victory.py`: Add `+3.0d` hysteresis on `disrupt -> intervene` (`mode=press`) re-entry.
  - `goals.py`: Add `_gated` guard right beside `_active_annex` at `gw_none` before logging `gfx nocand` / incrementing `afncnd`.
  - `vproact.py`: Skip Peace/Truce voluntary (`pro=1`) targets when `nodrain_dist > 450u` (with own-territory fallback for Corrino truce-456) and `au < 240` (keeps at-war targets and `br='asn'` retaliation unaffected).
  - **Match #88 (`corrino-hse`, `6aee07b`, random seed, `20261228-203213-4da034f2-b5eaa3e66e.log`):** **WIN — Corrino Hegemony at `g=9,106` (`blk=0`) + SOLO BASE-KILL** (`Harkonnen Carthag g=7,407`, `84.3%` in Wave 2; `HEALTH OK`, 0 invalid rows — now 3–0 on `corrino-hse`). Step 57 verified PASS: **`0` `gfx nocand`** across 152 min, `0` `kabort`, `0` `disrupt <-> intervene` oscillation, `38/47` (`81%`) rotation survival, `43/44` worm survival (`order gone 0`), clean Ecaz truce (`g=5,721`) while killing Harkonnen, and clean `accelerate` closeout (`g=8,450 -> 9,106`).
  - **Match #89 (`corrino-dom`, `1f1ddf4`, `20261228-205333-6af333b6-b6815252ee.log`):** **WIN — Corrino Hegemony at `g=8,223` (`blk=0`) + ONE-WAVE SOLO BASE-KILL** (`Harkonnen Carthag g=5,608`, `97.96%` in 1 attack window; `HEALTH OK`, 0 invalid rows — **8.2 min faster** than Match #82, now 3–0 on `corrino-dom`). Back-to-back **`0` `gfx nocand`** across 137 min, `90%` (`27/30`) rotation survival, `0` `kabort`, clean Atreides truce (`g=4,291`) while eliminating Harkonnen, and clean `accelerate` closeout (`g=7,510 -> 8,223`).
- **Step 58 (offline only).** The victory planner separates the faction's race ETA from public
  threat estimates. It credits confirmed military Annexes during public inactivity, charges
  unpaid orders cumulatively and excludes already paid occupations from future Authority needs.
  Disabled routes no longer earn proactive targeting bonuses. A stalled campaign needs fresh
  launch readiness to switch fronts, and destroying one of several Corrino bases no longer
  qualifies as an immediate one-on-one win.
  - Live checks remain open for a decisive Annex after 15 idle days, two simultaneous unpaid
    orders, a contested CHOAM deadline, and a sole rival with multiple bases. Watch for
    `accelerate` reversals if an occupation stalls and for missed attacks after a stall release.
- **Step 59 (offline only).** CHOAM forecasts refresh before decisions and after each purchase.
  The AI can preempt a funded majority unlocking before the next review, keeps long bids
  behind a faster rival deadline, and counts wartime army refill cash once. A one-lot
  Board Member finish can now clear the incremental investment restrictions.
  - Live checks remain open for quote changes during cooldown, a later seat denying an earlier
    majority, and a diluted 30% stake during a campaign. Check `choam`, `chbuy` and `chtx`
    for duplicate decisions and the amount left for recruitment.
- **Step 60 (offline only).** Main-base defense now uses the structure selected by
  `checkStructures` for alerts, distance, damage, investigation overrides and order lifetime.
  Neutral raids no longer count as a hostile faction column. Campaign recalls include
  shuttle travel, and the decision to spare a siege uses timely reinforcements. The last
  occupation guard is considered only after other defenders pass their eligibility checks.
  - Live checks remain open for simultaneous alarms at two Corrino bases, a neutral raid
    during a march and relief by shuttle. Compare `bcmem` targets and arrival estimates
    with `dkeep2`, `dquiet`, `dspare` and actual arrivals.
- **Step 61 (`14efd06`, live-verified in Matches #90–#91).** Chase withdrawals and resupply redirects now wait for an
  accepted Move before detaching the army. Stopping an empty order preserves the new walk.
  Siege rotations check deep-desert cost and remaining supply for each new walk, including
  retries. A closer, unaffordable route no longer hides a reachable refuge.
  - **Match #90 (`corrino-fev`, `14efd06`, random seed, `20261229-081231-c041dd60-964d754155.log`):** **WIN — Corrino Hegemony at `g=7,502` (`blk=0`)** (`HEALTH OK`, 0 invalid rows, 0 `bstall`, **`0` `gfx nocand`**, `11/11` Annexes `0` cancels, `0` rejected `dact`, `30/30` `strand` ok, `24.5%` CHOAM capping Vernius at `39.9%`, `c.ours/ours=1`, `capconflict=0`, `64/65` worm survival, clean `accelerate` closeout `g=6,620->7,502`).
  - **Match #91 (`corrino-afv`, `14efd06`, random seed, `20261229-083828-4decf88b-013412aa71.log`):** Photo-finish loss — Atreides Hegemony at `g=8,272` (`29,403` vs `29,731`, **328 Hegemony gap**) after Corrino solo-destroyed Fremen (`Tabr g=4,106`) and drove `Arrakeen` to `52%` HP (`HEALTH OK`, 0 invalid rows, `0` rejected `dact`, `31/31` `strand` ok, `0` un-fled Corrino worm deaths). Exposed 4 general bugs fixed in Step 62: (1) `PK_BREAK` sent a voluntary truce to `deny`-leader Atreides (`g=5,671`) over a single unit tagging disposable forward 3rd `ImpBase` while 2 home bases were safe, (2) `emit_phase_viab_bars` locked CP-capped Corrino (`65/65`, `Pm=819k`) in Phase 0 vs 52%-HP Arrakeen by gating urgent `0.50 * D_eff` on `Pm >= 1.15 * Da`, (3) `_rt_sinc` aborted a 74%-complete locally-winning `+1,800` Hegemony Special Region Annex (`Tabsan`) on `fc=0.47 < 0.50`, (4) `armyclaims.py` starved neutral Annex `pick` (`cand=0/1`) while holding `300–357` Authority during Phase 0 / `disrupt:1`.
- **Step 62 (`a881b04`, live-verified in Match #92):**
  - `peace.py` + `pairs.py`: Count living owned `MainBase`s (`_main_base_siege_counts`), blocking `PK_BREAK` whenever another living `MainBase` stands unbesieged, and veto `PK_BREAK`/`PK_FORCE`/`PK_CONSOL` against `bkl`/`bkcand`/`CONT_CONSOL` during `PLAN_LEVEL == 0` (`deny`) unless all living `MainBase`s are under existential siege (`lifeRatio < 0.95` or `spare_pw < 0`).
  - `bkcamp/gohelper.py`: In `emit_phase_viab_bars`, allow urgent `BC_GO_URG_MIN_D * D_eff` (`0.50 * D_eff`) floor without requiring `pmo >= 1.15 * Da` when `urg` is true and the faction is CP-capped (`cp_cap >= 55`, `used >= 0.85 * cp_cap`) or the target base is already damaged (`lifeRatio < 0.75`).
  - `heal/siegekeep.py`: In `_rt_sinc`, smoothly relax `SINC_WIN_BAR` from `0.50` (`pr <= 0.45`) down to `0.35` (`pr >= 0.65` or `srem <= 60s`) for active locally-winning occupations (`raw >= SINC_WIN_RAW`, militia dead).
  - `armyclaims.py`: Extend high-Authority neutral Annex exemption (`ex = 3`) in `build_siege_rally_exempt` to `intervene:2` outside Phase 2 GO (`>= 250` Phase 0/3, `>= 300` Phase 1) and add `neut_fb` fallback when `tgt == null` (`Annex` pick) has an affordable neutral (`acmin <= au`) while `acbs` is null or non-1-hop enemy.
  - **Match #92 (`corrino-hse`, `a881b04`, random seed, `20261229-091035-ec36c1e0-7373364248.log`):** Close loss — Ecaz Hegemony at `g=6,753` while Corrino had `Foliage` down to **`14.6%` HP** (`HEALTH OK`, 0 invalid rows, `0` `bstall`, `0` `gfx nocand`, `29/29` worm survival, `22/25` rotation survival, `0` `kabort`, `0` `PK_BREAK` / diplomacy faults; Step 62 clean with zero regressions). Exposed 3 general planner/ops bugs fixed in Step 63: (1) `victory.py` `+3.0d` re-entry hysteresis + missing last-chance Hegemony `press` override locked Corrino in `disrupt` for `650s` (`g=4,680–5,330`) while Ecaz dropped `15d -> 4d`, (2) `opsbrain/buying.py` `kr=500` Intel reserve deadlocked all combat ops for the final `150s` (`Foliage` `31% -> 14.6%`, `elr=2 -> 1d`) while holding `268–363` Intel, (3) `opsbrain/agents.py` pulled agents off `ILandsraad` during `disrupt`, decaying it `2 -> 0` (`538s` re-climb without `MDefenseSabotage`).
- **Step 63 (`d60bdf8`, live-verified in Match #93):**
  - `victory.py`: Drop `+3.0d` re-entry hysteresis when `elr <= VP_PRESS_CRISIS_D` (`15.0d`), and mirror `v_nhg_iv` last-chance `intervene` (`mode=press`, `nrk=late`) for imminent Hegemony (`elr <= 15d`, reachable via `emit_press_reach_gate`, not at peace).
  - `opsbrain/buying.py`: Raise `DS_FINISH_HP` (`0.08 -> 0.20`), add `DS_IMMINENT_ETA = 5.0d` release of `kres` when `0 < REAL_ETA <= 5d` so banked Intel buys combat ops (`MGearSabotage`/`MEMPBomb`/`MSupplyDrop`) instead of reserving 500 Intel for an unfinishable `MDefenseSabotage`, and let `sur_g` pass when `kres == False`.
  - `opsbrain/agents.py`: Retain 2 agents on `ILandsraad` in `build_agent_steer` and `build_agent_kick` when `PLAN_LEVEL >= 1` and `land_level >= 2` so temporary `intervene -> disrupt -> intervene` dips don't decay `ILandsraad 2 -> 0`.
  - **Match #93 (`corrino-dom`, `d60bdf8`, `20261229-094455-66563f68-12e5eae794.log`):** **WIN — Corrino Hegemony at `g=9,003` (`blk=0`) + Corrino Assassination of Harkonnen (`g=7,049`)** (`HEALTH OK`, 0 invalid rows, **`0` Corrino worm deaths** vs 62 vanilla, `0` `bstall`, `0` `kabort`, **`0` `gfx nocand`**, `0` `opcfail`, `32.7%` CHOAM, `11,683` Solari `+549/d`, `kr:0` endgame Intel release verified, now **4–0 on `corrino-dom`**).
- **Step 64 (live-verified in Match #94):**
  - `research/catalog.py`: Added `SandDiplomacy` to `CHOAM_TECHS` so `_emit_choam_pass` keeps all CHOAM-trading techs late-game when `!choam_live`.
  - `research/producers.py`: Moved Corrino `K_CORR_TAX` (`AdvancedEngineering` -> `ImperialTaxes`) ahead of `K_CORR_SPY` (`use_d = _INTEL_AGENCY_DAYS`), gated `K_GRIDEX` (`GridexPlane`) on `structs >= 6` & `sol_net < 200`, and lowered speculative `K_ASN_CELL` (`NegotiationTactics`) priority (`49.0 -> 46.5`) unless `isAssassinating` is live.
  - `research/select.py`: Added `-5.0` `prio` discount (`PROXY_PRIO_PENALTY`) on non-emergency Tier-2 proxy-owned techs alongside the `0.5x` `val_d` discount.
  - `quirks.py`: Lowered `PC_EARLY_SOL_MIN` (`40 -> 25`) with `sol >= 500` stock fallback, gated opening `ResearchHub` ramp on `has_sci || pc_net >= 45 || t >= 450`, added mid-game Knowledge scaling tier (`RH_KN_HIGH = 24`, `+9.0` at `structs >= 7` & `sol_net >= 60 / sol >= 950`), and capped `emit_mp_emerg` empire-wide (`< 2` `RecruitmentOffice`s, `< 1` if `sol_net < 30`).
  - `mainrank.py`: Raised `MAINB_RESEARCH_BONUS` (`75 -> 90` while `kn < 20`) and lowered `MAINB_CMD_CP_USED` (`25 -> 20`) with `+15` Solari-stress lift (`cp_used >= 18`, `sol_net < 40`, `45d` reserve horizon).
  - **Match #94 (`corrino-afv`, `976b027`, random seed, `20261229-103851-5ce0e930-7fccaf93ec.log`):** **WIN — Corrino Hegemony at `g=7,477` (`blk=0`)** (`HEALTH OK`, 0 invalid rows — **fastest `corrino-afv` win ever**, 13 min faster than Match #86 with all 3 Insane rivals alive!). Step 64 verified PASS: earliest `AdvancedEngineering` (`g=1,174`), `ImperialTaxes` (`g=2,240`), `SpyingLogistic` shifted to `g=2,522`, `NegotiationTactics` unsteered until `g=7,043`, `GridexPlane` `g=4,543`, `0` early CHOAM tech misfires, `kn` scaled smoothly past 17 (`18` @ `g=3,000`, `24` @ `g=4,000`, `30` peak, matching lobby's `18` techs), `min_wat = 17` (`0` negative snaps), `0` `bstall`, `0` `soldis`, `0` `kabort`, `0` `gfx nocand`, `soln = +291/+389` @ `g=3,000/4,000`.
  - **Match #95 (`hark-acs`, `976b027`, random seed, `20261229-121832-7bc7a461-085358df2e.log`):** **WIN — Harkonnen Hegemony at `g=6,064` (`blk=0`)** (`HEALTH OK`, 0 invalid rows — 101-min blitz win, `29.5k` vs `21.8k`, `64` Oppression casts, `0` villages lost across 12 rebellions, `0` `soldis`, `0` negative Water snaps, `0` worm deaths, `Main_Command` `g=1,662`, `Main_ResearchCenter` `g=2,770`, `kn=20.1 -> 28.9`).
  - **Match #96 (`hark-afv`, `976b027`, random seed, `20261229-124203-e07b33d7-7eb76d454f.log`):** Photo-finish loss — Fremen Hegemony at `g=6,754` (`28,851` vs `29,156`, **305 Hegemony gap**; `HEALTH OK`, 0 invalid rows, `0` villages lost to 9 rebellions, `0` Harkonnen worm/supply deaths). Exposed 4 general bugs fixed in Step 65: (1) `emit_mp_emerg` required `mpn < 6`, going silent for `4,313s` (`g=340 -> g=4,653`) while `mp < 45` in 81% of snaps (`mv% 76–93%`), (2) `oppgate` forced Oppression at `mp >= 40` even during an army wipe (`arm=4, cpf=48`), (3) `Main_RecruitCenter` had no Manpower-starvation priority (`g=3,911`), (4) `rally` committed into `0.81x` Yaur and `Carthag` `act=here` (counting 600k base guns with only `260k` mobile army), wiping 22 units (`35/58` of all deaths), plus `bkill` broke a 2,279s peace with `t2` Atreides while already fighting Fremen.
- **Step 65 (`f790983`, live-verified in Matches #97–#98):**
  - `quirks.py`: Added sustained-starvation tier (`mp < 45 & cpf >= 8 & mpn < 18 -> +32.0`) in `emit_mp_emerg` and unlocked a 3rd `RecruitmentOffice` once `structs >= 8` & `sol_net >= 40` (keeping `< 1` if `sol_net < 30` and `< 2` early).
  - `oppress.py`: Raised `oppgate` Manpower floor to `75.0` (`OPP_MP_REBUILD`) whenever `free_cp >= 12` so Oppression never starves emergency army rebuilds.
  - `mainrank.py`: Added `+35.0` priority & `45d` reserve horizon for `Main_RecruitCenter` when `structs >= 5`, `mp < 45`, and (`cpf >= 8` or `mpn < 15`).
  - `rally.py`: Removed sub-1.0 early-race discount and added mobile-power guards (`RALLY_HERE_MOB_K = 0.55`, `RALLY_COMMIT_MOB_K = 0.50`) so static Main Base gun power cannot spoof `M >= H` on field commits (preserving genuine `lifeRatio < 0.80` Main Base last stands).
  - `bkill.py`: Gated `r2` peace-break (`PK_BKWAR`) when `r2_wc >= 1` and `r2` is at war with `cur` unless `r2` is an imminent crisis (`<= R2_WAR_CRISIS_D`).
  - Added 4 Harkonnen 1v3 scenarios: `hark-acs`, `hark-afv`, `hark-sce`, `hark-fcv`.
  - **Match #97 (`hark-sce`, `f790983`, random seed, `20261229-131226-8c19a1b8-7e56722a8a.log`):** **WIN — Harkonnen Hegemony at `g=6,752` (`blk=0`)** (`HEALTH OK`, 0 invalid rows, `0` `bstall`, `0` `soldis`, `0` negative water). Step 65 verified PASS across the board: 3 `RecruitmentOffice`s (`g=321, 565, 4517`), `Main_RecruitCenter` `g=2,555` (22.6 min earlier), `mp=233..313` (`+23..+27/d`), `oppgate` cleanly held during war rebuild, **0 `<1.0` rally commits**, `0` villages lost to rebels, `reversal=5`, `capconflict=0`.
  - **Match #98 (`hark-fcv`, `f790983`, random seed, `20261229-133343-b3413d75-4fca726799.log`):** Loss — Vernius Hegemony at `g=6,002` (`IxianCore` `88%` HP; `HEALTH OK`, 0 invalid rows, `0` `soldis`, `0` negative water, `0` villages lost to rebels, Step 65 clean). Exposed 2 general campaign/ops bugs fixed in Step 66: (1) vanilla weighted-random op picker rolled `MScavengerTeam` over `MSupplyDrop` at `g=4,593` (Phase 1, 0 drops held), causing a `245g` `logabort`, (2) `emit_phase_viab_bars` locked CP-maxed Harkonnen (`65/65`, `564k`) in Phase 0 for `110g` while `MDefenseSabotage` finished prepping (`0.50 * D_eff = 734k > 564k`).
- **Step 66 (`6affed5`, live-verified in Match #99):**
  - `opsbrain/buying.py`: Extracted `_keep_only_when` and pruned non-critical ops (keeping `MSupplyDrop`, `MDefenseSabotage`, `CellSearch`, `InfiltrationCells`, `Assassination`) whenever `lvl2 || k_ph1`, 0 `MSupplyDrop` started/held, and `MSupplyDrop` is in `res`.
  - `bkcamp/gohelper.py`: Added `BC_POT_URG_MIN_D = 0.35` for `pfloor` (`pot_bar` Phase `0 -> 1` muster entry only, leaving `kill_bar` untouched) when `urg && uok` (urgent enemy finish + CP-capped or damaged target base).
  - **Match #99 (`hark-afv`, `6affed5`, random seed, `20261229-140048-e8417313-957b9f10f8.log`):** Loss — Fremen Economy (CHOAM) at `g=6,061` (`HEALTH OK`, 0 invalid rows, `0` `bstall`, `0` `soldis`, `0` negative water, `0` villages lost to rebels, 4 `RecruitmentOffice`s built, Step 66 `MSupplyDrop` filter & `BC_POT_URG_MIN_D` clean). Mid-game Solari slump (`g=3,500..5,000`, 33 negative-`soln` snaps) left Harkonnen buying 1 CHOAM share at a time (`free=0`) against Fremen's `+600..+1,600/d` Solari. Also audited Harkonnen low-HP/dying mechanics & meta ops: `rotate.py` rotates no-regen temp units (`H_Elite_2`, `H_Sleeper`) and low-HP peak-DPS Harkonnen units (`H_Demo` +200% missing-HP power, `H_Trooper` `MorbidClimax`, `H_Elite` `MeatArmor`) at `40%` HP, and `opsbrain/casting.py` never casts `MCombatDrugs` on Main Base assaults.
- **Step 67 (`20271dd`, live-verified in Match #100):**
  - `rotate.py`: Skip `!hasSafeRegen()` units (general — stops `H_Elite_2`/`H_Sleeper`/temp units walking home unable to heal), skip units with active `TCombatDrugs_Armies`, and lower rotation HP thresholds (`0.40/0.36 -> 0.20`) for Harkonnen low-HP peak-DPS units (`H_Demo`, `H_Trooper`, `H_Elite`).
  - `opsbrain/casting.py`, `slots.py`, `buying.py`: Cast `MCombatDrugs` (when `>= 3` allied armies engage) and `MSleeperAgents` (when `>= 2` / `>= 60k` enemy defenders are present) on Phase-2 Main Base assaults in Section 0, protect both in `KEEP_BK`, and exempt `MCombatDrugs` alongside `MGearSabotage` in Phase-1 `k_gsok`.
  - `research/catalog.py` & `research/producers.py`: Added `K_HARK_MARTIAL` (`MartialEconomy` -> `OppressionHeadquarter` + `+1` Militia slot) as a Harkonnen mid-game Slot-1 opportunity (`structs >= 5`, `prio=46.5`).
  - `econ.py` & `oppress.py`: Gated `OppressionHeadquarter` boost on `mp_net >= 10` & `wat_net >= 8`, and scaled `opscore` `OPP_NET` by `1.5x` during Solari slumps (`sol_net < 50`, `mp >= 60`, `free_cp < 12`).
  - **Match #100 (`hark-afv`, `20271dd`, random seed, `20261229-143017-b51ed424-df2173924d.log`):** Loss — Fremen Hegemony at `g=5,927` (`HEALTH OK`, 0 invalid rows). Step 67 verified PASS across combat & oppression: **`rotate.py`** skipped all no-regen/temp units and `ROT_HARK_LOW_HP = 0.20` got `9/10` rotated units to `safe` alive (`5` returned at `83–99%` HP); **`MCombatDrugs`** fired **2× on `Tabr`** (`why=basekill` `g=5,132, 5,222`) paired with `MDefenseSabotage` + `2× MGearSabotage`, driving `Tabr` `100% -> 67%` (`-33%` in Wave 2); **`oppress`** Solari-slump boost lifted `soln` `-29 -> +154`. Follow-ups: `MartialEconomy` started late (`g=5,532`, behind `AraakisButchers`/`LocalHubs`), and `spp` dropped to `0` at `g=5,220` through `g=5,910` (causing a 6-Spice tax miss at `g=5,251` and 7 late `soldis` disbands).
- **Steps 68–71 (`fb423c0`..`749ff16`, live-verified in Matches #101–#104):**
  - Harkonnen Spice village protection + late tax reserve (`Step 68`), raid relief focus + desert chase safety (`Step 69`), debt recovery force + shuttle feasibility (`Step 70`), refused-order separation + nested callback reconciliation + dispatched hunt power (`Step 71`).
  - **4-Match Harkonnen Validation (`2–2`, 39/39 Imperial Taxes paid, `0` villages lost to rebels, `0` `bstall`, `100%` exact order IDs):**
    - **Match #101 (`hark-afv`, `749ff16`, `20261229-154929-4035b191-5a57a2fa3f.log`):** Loss — Fremen Hegemony `g=6,753` (#2 Harkonnen `28,013`, opposite-map `bd=984u`). `9/9` taxes, `0` `soldis`, `0` neg water, `25` removals, `98/99` worm survival, `MartialEconomy` `g=4,158` (`1,374s` earlier). Surfaced `vplan_eval.py` `unrb == be` ordering bug (fixed in Step 72).
    - **Match #102 (`hark-fcv`, `749ff16`, `20261229-161422-e5a2af3e-90e74ef845.log`):** **WIN — Harkonnen Hegemony at `g=7,503` (`blk=0`)** (`HEALTH OK`, 0 invalid rows, `10/10` taxes, `0` `soldis`, `0` neg water, `0` villages lost, **`0` worm deaths match-wide**, `MartialEconomy` `g=3,271`, 2 `OppressionHeadquarter`s, `+1,380/d` Solari, `27.6%` CHOAM, `reversal=29`).
    - **Match #103 (`hark-sce`, `749ff16`, `20261229-164048-c6c2b276-72d21ff055.log`):** **WIN — Harkonnen Hegemony at `g=8,253` (`blk=0`)** (`HEALTH OK`, 0 invalid rows, `11/11` taxes, `0` `soldis`, `MartialEconomy` `g=2,072`, 4 `OppressionHeadquarter`s, `80/80` Oppression casts with Cron Vatia, 45 CHOAM block buys stopping Ecaz, `18` structs).
    - **Match #104 (`hark-acs`, `749ff16`, `20261229-170210-dc427de4-af175fcefd.log`):** Loss — Atreides Hegemony `g=6,753` (#2 Harkonnen `24,246`, `9/9` taxes, `0` neg water, `20` removals, `17/17` worm survival, `50/50` Oppression casts, `MartialEconomy` `g=4,809`, clean Phase-0 refusal vs `1.5M–1.8M` Arrakeen).
- **Step 72 (`2b4cadf`, verified offline):**
  - `vplan_eval.py`: Moved `JEq unrb == be -> u + 'deny'` above `build_home_defending` in `emit_press_reach_gate` so a home-defense rally/hunt while already in `disrupt` cannot bounce back into `intervene:2` with `pm=0`.
- **Step 73 (`0023c16`, live-verified in Match #105):**
  - `solcarry.py`: Exempted `CraftsWorkshop` from hard NaN carry veto (`stock >= 300`, `net > -40`) and avoided double-penalizing its upkeep; raised `ResearchHub` `BOTTLENECK_EXEMPT` ceiling (`RES_KNOWLEDGE < 10 -> < 18`); added `stock < -100` & `net < -3` debt floor to `build_sol_balance` (stopping transient spice-outage wipes).
  - `pillagecost.py`: Lowered `SPEC_HEG_MID` (`18,000 -> 6,000`) to eliminate the mid-game Special Region Annex dead zone.
  - `thresholds.py`, `wdem.py`, `econ.py`: Removed `DataCenter` from `TURRET_DEMOLISH`, moved `DataCenter` to end of `WDEM_FILLERS` + protected it whenever `intel_net < 15` or `intel < 500`, raised `DC_INTEL_MIN` (`12 -> 18`), and boosted first `OppressionHeadquarter` (`+50`, `OO_MIN_MP_NET 10 -> 6`, `OO_MIN_WAT_NET 8 -> 4`).
  - `world.py`, `bkcamp/gohelper.py`, `army.py`, `docs/strategy/DOCTRINE.md`: Added durability `pw` proxy for 0-power carrier flagships (`H_Frigate` `~192k`), relaxed CP-capped `BC_POT_HARD_MIN` (`0.75x = 390k` when beating `1.25 * Da`), added `'Demo'` to `army.py` `t1_ids` so `cpupg` upgrades excess `H_Demo` -> `H_Elite`, and rebalanced Harkonnen `Siege` doctrine (`Gunner 25 / Executioner 40`).
  - `strand.py` & `tradegoods.py`: Bypassed Airfield Shuttle checks for non-deployed flying ships/frigates (stopping `H_Frigate`/`H_Sting` order-ripping), and added `TG_INF_WAR_FLOOR = 100` Influence buffer during active wars/campaigns.
  - **Match #105 (`hark-acs`, `0023c16`, random seed, `20261229-175416-619f27ae-8e8668e0e4.log`):** **WIN — Harkonnen Hegemony at `g=6,753` (`blk=0`)** (`HEALTH OK`, 0 invalid rows, `9/9` taxes, `0` neg water, `0` `soldis` through `-57` Sol dip). Massive A/B gains vs Match #104 (`hark-acs` loss @ `g=6,753`): **`+4,590` Heg** (`24,246 -> 28,836`), **`4/4` `CraftsWorkshop`s** (`vheg.p 1,920 -> 4,032`, **`+110%`**, `PassInt +944`), **`6/6` `DataCenter`s surviving** (vs `2` built / `2` demolished; `max Intel 232 -> 568`, **`7x` ops cast** `2 -> 14`), **`2` `OppressionHeadquarter`s** (vs `0`), **`+26%` avg `kn`** (`MartialEconomy` `-1,241s`), **`+83%` `H_Elite` / `-24%` `H_Demo`**, **`0` `shdrop`** (vs `9`), and **`0` Influence sells** (vs `170` Inf liquidated).
  - **Match #106 (`hark-afv`, `d7036d8`, random seed, `20261229-182620-b2b195ba-3137fee680.log`):** Loss — Fremen Economy (CHOAM) at `g=5,022` (`HEALTH OK`, 0 invalid rows, Harkonnen arrived at `Tabr` at `g=5,020` with `sup=674k`). Exposed 6 CHOAM & ally-war bugs fixed in Step 74: (1) `chstake.py` lacked cheap-share exemption for non-Corrino `CH_STAKE` factions (`0` shares bought at `px=25..67` while holding `1,889–2,657` Sol), (2) `choam.py` `bkw_ok` forgot to waive the `PLAN_LEVEL >= 1` war/CP floor when `V_TGT` is on route `'choam'`, (3) `chbudget.py` bypassed `sres` only at `>= 44%` / `<= 10d` and kept `150` Solari at final-click danger while failing to protect `500` Solari `MDefenseSabotage` kit on non-decisive dribbles, (4) `spicearb.py` had zero CHOAM-race awareness, (5) `bkill.py` gated `r2` ally protection on `areAtPeace` (missing Neutral Vernius at `g=4,100`), (6) `vplan_eval.py` promoted allies fighting a CHOAM leader to `V_TGT2` merely for `heg(c2) >= heg(tg)`.
- **Step 74 (`d895d46`, live-verified in Match #107):**
  - `chstake.py`: Added `CH_STAKE_CHEAP_PX = 80.0` cheap-share exemption for all `CH_STAKE` factions (`tgt > 0`, `sol_net > 0`, `free - wr >= 5*qb + 400`), lowered `CH_BLOCK_EARLY_SH` (`0.28 -> 0.22`) and `CH_BLOCK_EARLY_SOL` (`1200 -> 800`).
  - `choam.py`: Waived `bkw_ok` war/CP floor & `protect_war_cash` when `V_TGT`'s route is `'choam'`, dropped `cp_used >= 85%` on emergency block (`>= 38%` / `<= 15d`), and lowered early block entry (`>= 22%` CHOAM / `>= 25%` any).
  - `chbudget.py`: Lowered `CH_BLOCK_BYPASS_SH` (`0.44 -> 0.38`) & `CH_BLOCK_BYPASS_D` (`10 -> 18`), cleared `b_keep = 0` unconditionally at `crit_now || lsh >= 0.45 || dl <= 5d`, and added `CH_BLOCK_KIT_KEEP = 500` during L2 `intervene` on non-decisive dribbles.
  - `spicearb.py`: Added `_emit_choam_race` (`target_tr = tfloor` with `m='chm'` at rival `eta <= 30d` or `sh >= 35%`; waive `tfloor = 0` when rival finishes before Guild Tax or `sh >= 45% & eta <= 10d`).
  - `bkill.py` & `vplan_eval.py`: Removed `areAtPeace` precondition on `r2` ally protection (`r2_wd`) and required `heg(c2) >= LATE_HEG * LATE_KEEP` or `REAL_ETA[c2] <= VT2_RIVAL_ETA` before promoting an ally fighting the leader to `V_TGT2`.
  - **Match #107 (`hark-fcv`, `d895d46`, random seed, `20261229-190139-52bcbd87-422405ae0e.log`):** Loss — Assassinated by Fremen at `g=8,080` while **leading Hegemony (`fin=34d` vs Fremen `58d`, Corrino `68d`)** (`HEALTH OK`, 0 invalid rows). Step 74 verified PASS on CHOAM (`60` cheap shares bought at `px=47..79`, zero CHOAM threat). Exposed 2 counter-assassination bugs fixed in Step 75: (1) `sol=-422` at detection (`g=7,348`, `pc=25%`) locked out `CellSearch` (`200` Solari) for `617s` while holding 70 CHOAM shares worth ~8,000 Solari, (2) `research/defend.py` `DEF_ASSASSIN_DL_DAYS = 20.0` rejected the 2-tech `DiplomaticManoeuvers -> CounterMeasures` chain as `W_LATE`.
- **Step 75 (`4c70ea4`, live-verified in Match #108):**
  - `chbudget.py` & `choam.py`: Added `emit_assassin_sell` in `_stake_buy` immediately after `vanilla_gate`, selling 5–20 CHOAM shares when `sol < 300`, an incoming assassination is detected, market is open, and `getShareSellPrice > 0`, funding emergency `CellSearch` / counter-ops even in debt.
  - `research/defend.py`: Changed `DEF_ASSASSIN_DL_DAYS` (`20.0 -> 0.0`) so `CounterMeasures` (and its prerequisite `DiplomaticManoeuvers`) is never rejected as `W_LATE` during a live detected assassination.
  - **Match #108 (`hark-sce`, `4c70ea4`, random seed, `20261229-192958-358b9d00-52a79959fa.log`):** **WIN — Harkonnen Hegemony at `g=6,755` (`blk=0`)** (`HEALTH OK`, 0 invalid rows, 13 removals, `0` `bstall`, `9/9` Imperial Taxes, `0` `soldis`, `0` worm deaths, `0` supply deaths, `75/75` Oppression casts / `0` villages lost to rebels, `vheg.p = 4,800` peak vs Ecaz `0`, `+7,654` Heg margin). Step 74 verified across all 3 mechanisms: `75` cheap shares (`px <= 100`), `202` total shares (`14.3%`) blocking Ecaz (~`37.5%`), and `spicearb m='chm'` (`2x`). Step 75 unexercised (no detected assassination on Harkonnen).
  - **Match #109 (`hark-acs`, `4c70ea4`, random seed, `20261229-195335-7a819d05-5e485e76b2.log`):** **WIN — Harkonnen Hegemony at `g=7,503` (`blk=0`)** (`HEALTH OK`, 0 invalid rows, `0` `bstall`, `0` `opcfail`, `10/10` Imperial Taxes, `0` `soldis`, `48/48` Oppression casts / `0` villages lost to rebels, `17,786` Solari `+955/d`, `44` Water `min 6`, `4/4` `CraftsWorkshop`s, `5` `DataCenter`s, `2` `OppressionHeadquarter`s, `65/65` CP / `21` armies, `+6,510` Heg margin). Defeated **3 Atreides assassinations** (`CellSearch` launched in `0/2/2s`) and verified **Step 75 `CounterMeasures` (`dl=0.0`) live** (`g=7,429`: `CruelReputation -> CounterMeasures`, `w_own=defend`, `dlsrc='-'`). Step 74 cheap-share buying fired (`50` shares @ `px=29.7..66.7`, `262` total / `14.4%`).
  - **Match #110 (`hark-afv`, `4c70ea4`, random seed, `20261229-201538-f4c74685-6d24d9938a.log`):** **WIN — Harkonnen Hegemony at `g=7,392` (`blk=0`)** (`HEALTH OK`, 0 invalid rows, `0` `bstall`, `0` `kabort`, `9/9` Imperial Taxes, `0` `soldis`, `0` Harkonnen worm deaths `34/34` `wsafe`, `37/37` Oppression casts / `0` villages lost to rebels, `24` ops cast, `6/6` `DataCenter`s, `2/2` `CraftsWorkshop`s, `1` `OppressionHeadquarter`, `63/65` CP, `+3,015` Heg margin — **first-ever Harkonnen win on `hark-afv`**, **3–0 on `4c70ea4`**). Step 74 fired decisively: `20` cheap-share buys (`px=41+`), `87` `chbuy` blocks (`221` shares bought, `244/1,568 = 15.6%`) capping Atreides (`+1,569/d` Solari) at `44.5%`, `spicearb m='chm'` (`12x`, `flr=0.0` cashouts), clean Vernius ally-war protection, and 4 Fremen villages taken/liberated (`vheg.p` `3,744 -> 1,248`).
- **Step 76 (`2356951`, live-verified in Match #111):**
  - `factions/common.py` (new, 123L) & `factions/profiles.py` (new, 61L): Shared `is_faction`, `has_attr`/`jump_if_attr`, data-driven 12-councillor `COUNCILLORS` registry (`cron`, `feyd`, `kudu`, `piter`, `irulan`, `mohaim`, `garon`, `jessica`, `paul`, `jamis`, `stakkanov`, `bronso` verified in `data.cdb`) + `has_councillor`, and extracted static faction profile tables from `thresholds.py`.
  - `factions/corrino/doctrine.py` (new, 130L) & `doctrine.py`: Extracted Corrino `C_Drone`/`C_Special` floor and `LongCannons` bypass (`doctrine.py` shrank to 1,177L). Migrated existing inline councillor checks in `oppress.py`, `oppcost.py`, `annex/valuation.py`, `trade.py`, and `peace.py` to `has_councillor`/`has_attr`.
  - `factions/harkonnen/oppress.py` & `operations.py`: Wired Cron Vatia (`+25` rebel-bounty credit + `+40` build-speed bonus on villages with constructing buildings) and Umman Kudu (`OPS_DRUG_HI 1.4 -> 1.75` for `+1 armor` aura).
  - `bkcamp/phase.py`, `bkcamp/gohelper.py`, `vproact.py`: Fixed base-kill conversion stalls — Phase-1 `PRESS_CUT` muster priority when `Pm >= kill_bar` & (`kit` or damaged base), CP-capped + `kit` `0.55/0.50 * D_eff` floor when beating `1.15 * Da`, `_emit_need_bait` solo `kit` `1.25 * Da` launch bypass, and balanced anti-passivity thresholds in `vproact.py` (`PROACT_WIN_ETA 35 -> 22`, `PROACT_WIN_FAR_ETA 60 -> 40`, `550k`, `0.90`).
  - **Match #111 (`hark-fcv`, `2356951`, random seed, `20261229-213101-32050cb0-fb06e9dcf0.log`):** Loss — Fremen Hegemony at `g=6,003` (`HEALTH OK`, 0 invalid rows, `8/8` taxes, `0` `soldis`, `0` post-flee worm deaths `74/74`, Cron Vatia `cr=1` verified on `72/72` `opick`). Step 76B unlocked 3 waves on Vernius `IxianCore` (`100% -> 60%`), exposing 4 base-kill lethality bugs fixed in Step 77: (1) premature `vproact` war at `g=2,410` with 8 structs / 55 CP / 0 `MDefenseSabotage`, (2) Wave 2 `logabort` 45s after `1->2` (`nd=307`, 0% dmg), (3) Wave 3 `sdrop` wasted `MSupplyDrop` on transit zone `Qafbu` starving 6 units + Hero at `IxianCore`, (4) Intel flatlined at `13.0` for 11 min (only 1 `DataCenter` before `g=4,302`).
- **Step 77 (`18e8148`, live-verified in Match #112):**
  - `vproact.py`: Raised fresh proactive base-kill maturity floors (`PROACTIVE_MIN_STRUCTS 7 -> 9`, `PROACTIVE_MIN_CP 55 -> 60`, `PROACTIVE_MIN_PW 550k -> 600k`) while keeping `PROACT_WIN_ETA=22`, `PROACT_WIN_FAR_ETA=40`, `PROACTIVE_MAX_ENEMY_K=0.90`, and incumbent damaged-base continuation.
  - `bkcamp/logcheck.py` & `bkcamp/phase.py`: Added `emit_prelaunch_log_block` blocking `ph=1->2` when `max(nd, sd) > 300u` without `MSupplyDrop` held/started, worm ride, or forward Airfield (bypassed on `urg`, `REAL_ETA <= 20d`, or damaged base).
  - `sdrop.py`: Protected `MSupplyDrop` during Phase-2 `basekill` (`nd < 2`) from burning on transit zones (`oz != be.zone`) unless units are critically starving (`<= 20%`).
  - `econ.py`: Added early/mid `DataCenter` floor (`+75` when `structs >= 5` & (`intel_net < 10` or `intel < 150 & intel_net < 15`), `watn >= 6`, `soln >= 15 || sol >= 300`) so Intel never flatlines mid-game.
  - **Match #112 (`hark-fcv`, `18e8148`, random seed, `20261229-220339-1e6d7a72-d1bb4b20e5.log`):** **WIN — Harkonnen Hegemony at `g=7,973` (`blk=0`)** (`HEALTH OK`, 0 invalid rows, `0` `bstall`, `10/10` Imperial Taxes, `0` `soldis`, survived Fremen's assassination with 3 `CellSearch` ops, `DataCenter` floor broke Intel flatline & doubled ops `7 -> 14`, `vproact` maturity gate prevented premature war; **4–0 across all 4 Harkonnen rosters**). Surfaced 2 base-kill polish items: backline Oppression rebellions during `ph=1` muster and `ph=1->0` dropping `kr=500 -> 150` mid-campaign.
- **Step 78 (`4d08763`, live-verified in Match #113):**
  - `factions/corrino/economy.py` (new, 180L), `quirks.py` (895L), `quirkscore.py` (677L): Extracted Corrino building quirks out of `quirks.py`/`quirkscore.py` and wired **Princess Irulan** (`has_councillor(..., 'irulan')`) to unlock 2× high-ROI stacking and +1 `ResearchHub` cap in any village.
  - `councilobj.py`: Fixed **Gaius Helen Mohaim** bug (`L425`) by calling `LandsraadManager.getInvestmentIncrement(lm, x)` instead of hardcoded `per = nx`.
  - `factions/harkonnen/operations.py` & `opsbrain/buying.py` (net 0L): Wired **Piter De Vries** (`has_councillor(..., 'piter')`) to lower surplus/P0 Intel floors (`300/200 -> 240/160`).
  - `factions/smugglers/annex.py` (new, 66L), `factions/vernius/annex.py` (new, 28L), `factions/atreides/annex.py` (new, 13L), `annex/valuation.py` (1,241L, -51L): Extracted Stakkanov and wired **Bronso Vernius** (`+18` single-neighbor chain bonus) and **Young Paul** (`+20` Sietch region priority).
  - Added 4-way aggressive modded-AI stress-test scenario `testbed/scenarios/hark-afv-mod4.json` (`VANILLA_FACTIONS: []`).
  - **Match #113 (`hark-afv-mod4`, `4d08763`, random seed, `20261229-222356-6a810e37-4a26b42546.log`):** 4-way Mod-vs-Mod stress test reached `g=5,157` before vanilla Heaps particle-trail AV (`TrailObj.updateTrail`, `0` injected frames). Across all 4 modded factions: `24/24` Imperial Taxes paid (`6/6` each), `0` `soldis`, `0` worm deaths (`wflee 132 / wsafe 122`), max target-switch warning `x7`, Medium-AI Harkonnen #2 (`21,557` Heg, `16` structs, `65` CP) behind Insane-modded Fremen (`22,666`), and Fremen+Atreides coalition drove Vernius `IxianCore` to `40.9%` HP (`kstrike 5`, `kabort 0`). Exposed coalition `MDefenseSabotage` lockout in `designate.py` (3/5 waves lacked Defense Breaches).
- **Step 79 (`9b25115`, live-verified in Match #114):**
  - `factions/harkonnen/oppress.py`: Hold manual Oppression during active `PLAN_LEVEL >= 2 && PHASE >= 1` (unless `sol < 300 && sol_net < 0`), preventing backline rebellions from pulling strike armies off base-kill musters.
  - `opsbrain/buying.py` (1,292L, -6L): Preserve `k_p0_ds` (`kr=500`) whenever `PLAN_LEVEL >= 2 && ILandsraad >= 2 && intel >= 250` so transient `ph=1->0` dips don't dump banked `MDefenseSabotage` Intel.
  - `opsbrain/designate.py`: Allow `PLAN_LEVEL >= 2 && PHASE >= 1 && ILandsraad >= 2` coalition members to self-prep `MDefenseSabotage` when no partner currently holds/prepares it (`bt < 2`).
  - `factions/fremen/operations.py` (new, 67L), `factions/smugglers/operations.py` (new, 277L), `opsbrain/casting.py` (900L, -283L): Extracted Fremen and Smugglers op-casting cleanly out of `casting.py`.
  - **Match #114 (`hark-afv-mod4`, `9b25115`, random seed, `20261229-225513-1cf0077f-e9e0a50aba.log`):** **4-Way Mod-vs-Mod WIN — Medium-AI Harkonnen Hegemony at `g=7,414` (`blk=0`) vs 3 Insane-AI modded rivals** (`HEALTH OK`, 0 exceptions, 0 invalid rows, `32/32` Imperial Taxes across all 4 factions, `0` `soldis`, `0` faction worm deaths, Fremen assassinated Vernius `g=4,483`, Harkonnen defended `Carthag` `100% -> 99.3%` across 4 Fremen waves). All 4 Step 79 features verified live: `factions/fremen/operations.py` (`30` ops / `0` `opfail`), `0/18` Harkonnen Oppressions during `ph>=1`, `intel>=250` `kr=500` preservation, and coalition backup `MDefenseSabotage` (Harkonnen self-prepped & cast on `Arrakeen` `g=6,224`). Exposed screened-base `_bk_wave_arrival` deadlock (`bkopx why=noarmy`) and `sand=True` `kring` placement.
- **Step 80 (`06d7f6c`, live-verified in Match #115):**
  - `opsbrain/fieldops.py` (467L, -60L): Relaxed `_bk_wave_arrival` (`BK_OP_MIN_ARMIES 4 -> 3`, `BK_OP_MIN_BASE 2 -> 1`, `BK_OP_MIN_HIT 3 -> 2`, `BK_OP_MIN_LOCK = 2` fighting inside `BREACH_R`) so actively screening defenders at `65–95u` cannot lock out `MDefenseSabotage`, `MGearSabotage`, or `MEMPBomb`.
  - `factions/corrino/operations.py` (new, 81L) & `factions/atreides/operations.py` (new, 159L) & `opsbrain/ceasefire.py` (4L shim): Completed faction operations modularization across Harkonnen, Corrino, Fremen, Smugglers, and Atreides.
  - `bkcamp/ring.py` (342L): Expanded `kring` search to 3 concentric radii (`130/155/180u` × 16 bearings = 48 candidates) with raised `BC_KS_SAND` (`3 -> 4.5`) so staging rings pick safe rock over open sand.
  - **Match #115 (`hark-sce`, `06d7f6c`, random seed, `20261229-232515-fbb10110-b0464fd8f8.log`):** **WIN — Harkonnen Hegemony at `g=7,396` (`blk=0`)** (`HEALTH OK`, 0 invalid rows, `13` removals, `0` `bstall`, `0` post-flee worm deaths `53/53`, `60/60` Cron Vatia Oppression casts `bn=25`, `10` ops, clean `accelerate` closeout `g=6,770 -> 7,396` — **5th consecutive Harkonnen win across all 4 rosters + 4-way Mod-vs-Mod**).
  - **Match #116 (`corrino-fev`, `06d7f6c`, random seed, `20261229-234254-bf635496-b5a47ca75d.log`):** Loss — Fremen Hegemony at `g=6,516` with `Tabr` at `55%` HP (`HEALTH OK`, 0 invalid rows, `8/8` taxes, `0` `soldis`, `0` Corrino worm deaths). Step 80 verified PASS: `kring sand=false`, Wave 1 (`-45%` HP) fired `MDefenseSabotage` + `MEMPBomb` + `MInterdictionZone` with `0` `bkopx` blocks, Corrino modules `0` errors. Exposed 2 Wave-2 finishing bugs fixed in Step 81: `gohelper.py` `JSLt(pmo, army)` cliff snapped `kill_bar` up +40% (`580k -> 813k–972k`) triggering `PRESS_CUT rq=0` on 8/10 ticks, and `phase.py:kg_nt` skipped stamping `KIT_WANT[be]` when `urg` or `hp < 0.85`.
- **Step 81 (verified offline, queued for `corrino-fev` rematch & `hark-sce-mod4`):**
  - `bkcamp/gohelper.py` (1,090L): Removed `JSLt(pmo, army)` cliff-edge gate on `urg && uok` floor relaxation so `floor = 0.50 * D_eff` unconditionally on CP-capped / damaged-base urgent campaigns.
  - `bkcamp/phase.py` (1,297L): Protected Phase-1 muster (`spe = min(pm, spg)`) in `PRESS_CUT` when `urg` or `lifeRatio < 0.85`, and moved `KIT_WANT[be] = t` stamping above `urg`/`BC_DMG_LIFE` launch-bypass jumps so `buying.py` preps a 2nd `MDefenseSabotage` during Wave-2 rebuild without blocking launch.
  - Added 4-way aggressive modded-AI scenario `testbed/scenarios/hark-sce-mod4.json` (Harkonnen, Smugglers, Corrino, Ecaz; `VANILLA_FACTIONS: []`).
- **Step 68 (`fb423c0`), Harkonnen economy during base assaults. Live impact unverified.** In #100 the Tabr attack
  launched at g5075. Harkonnen cast Oppression at Ars-tah and Arariyah at g5092 and g5094.
  Those villages held both Refineries. Rebels occupied Arariyah at g5161 and Ars-tah at g5191,
  four seconds after a further cast there. Both were still occupied at g5923–5924. Earlier
  casts also carried rebellion risk. The logs do not identify which cast triggered each revolt.
  `spstep` shows 751 → 738 at g5200 against a fixed tax of 744. The source of that stock loss
  is unknown. #97 also had late drops and paid its eighth tax with just two Spice left.
  - Check `opshield` against `bcamp`, `opick`, `occ` and `snap.spp`. Confirm manual casts move
    away from Spice during mobilization, then resume when the army is released. Track Solari
    income and disbands against the seven late `soldis` in #100.
  - Check `rdec` and actual `rdev` starts for Advanced Engineering and Martial Economy. In #100
    Arrakis Butchers took the only opportunity slot. Local Hubs later won a separate defense
    decision at g5137. Track Workshop timing and whether the Office of Order becomes affordable.
  - Check `sparb.flr`, `taxpre`, `spstep`, `taxat` and `snap.soln` across factions for the cost and
    reliability of the late reserve. See [AI policy](docs/AI-POLICY.md) for the decisions.
- **Step 69 (`590bc85`), raider relief and pursuit. Live impact unverified.** In #100 at g5360 Harkonnen sent
  three armies (163,533 power) to clear four rebels at Arariyah. They aborted `weak` at g5361.
  Threat rose from 132,010 to 564,075 with zero turret cover. The increase nearly matches
  an Atreides hero (432,060) visible at a separate dismantling about 320 units away. The log
  lacks its path endpoint at the abort, so the cause of that spike remains uncertain. By
  g5390 threat was 132,122 and all three potential responders were claimed.
  - Distant faction units moving slightly closer could deter a relief force even when their
    path ended outside the fight. Apply the arrival check in [AI policy](docs/AI-POLICY.md)
    throughout raider hunts. The launch check also includes foreign raiders near the core.
  - Target selection previously grouped unrelated raids by their shared null owner. Bind a
    relief target to the village and group only members of that raid. Preserve the selected
    target of a neutral chase. Check `hunt` rows with `act = nogroup`, group sizes, early `weak` aborts and
    time to clear occupied Refineries. Watch for genuine reinforcements with unknown paths.
  - Code review found that zero enemy cover skipped the deep desert check in running chases.
    Check `hunt` desert withdrawals and supply losses on open sand, including close fights
    where a strong group should finish the target.
- **Step 70 (`7ada985`), preserving defenders during insolvency. Live impact unverified.** In #100 Harkonnen
  had seven successful `soldis` at g5734–5924. After two cuts at g5797, the g5820 snapshot
  showed one army. Base pressure (`sgnear`) repeatedly opened emergency recruitment. At g5908 and
  g5924 the AI cut two more H_Demo units worth 2 Solari/day each against persistent daily
  deficits of 38 and 39. See [AI policy](docs/AI-POLICY.md) for the new recovery reserve.
  Check whether it preserves enough strength to reclaim a producer and how long debt persists.
  - At g5904 the AI dispatched two armies to rally at Tuowahad. At g5905 a hero and a
    demolition unit lost Patrol orders after shuttle refusals for missing Solari. Refusals
    recurred at g5911 and g5917. The log does not link every refusal to a rally order.
  - Arrival estimates used to accept a single airfield at both ends and ignore the fare.
    They now share the siege supply route check. Public estimates omit the treasury check.
    Compare `shdrop`, actual arrivals, late contest rejections and `rally` dispatches during
    debt. The fare check is per trip and does not reserve funds for simultaneous departures.
- **Step 71, offline report corrections.** Rechecked selected Harkonnen rows from #100.
  - At g4310 the Ars-tah hunt returned a null order ID and `ok=false`. Retain the attempt
    and report a refusal. It contributes no active order, response or reissue.
  - The Hadmon Pillage (9335) logged its end before the stop at g902. The detailed report
    now identifies `AIUnits.unitMicroManagement` as the caller. Repeated cleanup callbacks
    on order 7598 count once. See [log contract](docs/LOG-CONTRACT.md) for callback ordering.
  - At g600 Tab-lon had 59,879 available, 27,379 selected and 8,552 hostile power.
    The corrected launch estimate is 3.20. No game code or archived evidence changed.
  - All 132 offline tests across the eight reporting and log reader suites passed.
    The build checks below cover the last gameplay change in Step 70.
- **Build checks.** Both default boots passed `bcheck` with 0 issues (`746` appended functions, `590,502` ops each). All `249` modules passed `check_rule_size`. The test policy, `namecheck` and all `81` targeted tests (`test_log_schema`, `test_emitted_sections_run`, `test_downcast`, `test_livecheck`, `test_combatreview`, `test_ownership_report`, `test_scope_diagnostics`) passed. Pinned game build `26892463`. Launch through Steam and close the game before `testbed` or `install`.
- **Latest verified live (all 4 wincons enabled):**
  - **Match #65 (`corrino-dom`, `6666431` / Step 29):** Loss — Atreides Economy win `g=6,799`. Drove Step 30 (`ab92b69`).
  - **Match #66 (`corrino-fev`, Step 30):** Loss — Fremen Economy win `g=7,320` after Corrino solo-killed Ecaz `Foliage` (`g=4,040`) and assassinated Vernius (`g=6,146`). Drove Step 31a/31b (`f53ca5c`, `a73354f`).
  - **Match #67 (`corrino-afv`, Step 31a+31b):** Loss — Vernius Hegemony win `g=7,503`. Verified Step 31a economy turnaround + Step 31b `PK_CONSOL`/`aneadem`/`reputation`; drove Step 32 (`ed07a99`).
  - **Match #68 (`corrino-dom`, Step 32):** Photo-finish loss — Atreides Hegemony win `g=9,004` after Corrino solo-killed Harkonnen `Carthag` (`g=6,210`), stopped Atreides CHOAM (`28.39%` #1), led Hegemony at `g=9,000` (`28,326` vs `28,121`) with `+1,298/d` Solari, `0` `soldis`, `0` `Resupply` corridor deaths, `0` ally backstabs. Drove Step 33 (`868f00c`).
  - **Match #69 (`corrino-dom`, Step 33 `868f00c`, `20261227-125020-dbf5ffcd-da05dfc1cf.log`):** Photo-finish loss — Atreides Hegemony win `g=8,251`. Step 33 cut removals -59% (`76 -> 31`), `rot` deaths `44/75 -> 0/0`, delivered 4-op basekill combo; drove Step 34 (`cb3dad2`).
  - **Match #70 (`corrino-dom`, Step 34 `cb3dad2`, `20261227-132757-2232e9af-32ad60ca8c.log`):** Late Hegemony loss at `g=9,753` (162.5 game min, `HEALTH OK`, 206,196 rows, 0 invalid) — massive validation of Steps 30–34: **0 negative Solari snaps all match (`soln` min `+5/d`, end `+1,407/d`)**, CHOAM `m=block` fired **279x** (`302` lots bought, `28.6%`), rotation survival **`18/20` (`90%`, `14` back in)**, solo-killed Harkonnen `Carthag` (`g=8,551`, **`85.8%` in one wave**) with full `MDefenseSabotage + MGearSabotage + MEMPBomb` combos, `0` Corrino worm deaths, `0` `PK_CONSOL` contender truces, `0` phantom `accelerate` throws, `0` diplomacy consistency faults (`why front 7`, `consol 3`, `dlead refused 6/6`), `afocus camp 4`, only `32` removals over 162.5 min. Remaining gap: Corrino finished at `26,459` Hegemony (`14` structs, `28.6%` CHOAM) while Atreides closed `30k` Hegemony after Corrino switched targets `Atreides (89%) -> Harkonnen (killed g8,551) -> Atreides`.
- **Major shipped waves (Steps 24–34):**
  - **Steps 24–34 (`d2fd7b4`..`cb3dad2`):** `shipbrain`, `deployunits`, Fuel Cell reserve, assassination overhaul, early-game optimization, rule-size refactor (`d888427`), Match #65–#69 CHOAM/economy/council/ship/retreat/rotation/ally/sabotage/PK_CONSOL/accelerate fixes (`ab92b69`, `f53ca5c`, `ed07a99`, `868f00c`, `cb3dad2`), and competitive FFA `reputation.py`, `frontcap.py`, `armyclaims.py` `aimod_bk_divert`, `annex/pick.py` NEA fallback (`a73354f`).
- **Stable foundation:** Delegated steering v4 (`gcap {rq: 7, cmd: 63, v: 4}` live-smoked), `combatreview v5`, `bcheck argtype`, public-only coalition forecasts.
- **Environment:** `testbed off` clears macro slots (`mod.clean_macros`); human-vs-AI play and the multi-seed release gate are unrun.

## Next, in order

1. **Close the late-game Hegemony conversion gap (14 -> 17+ structs / faster base-kill finishing on `Atreides`/`Vernius`):** audit why Corrino stayed at `26,459` Hegemony (`14` structs, `+19/d`) at `g=9,753` (target-switching cadence `Atreides 89% -> Harkonnen -> Atreides` + Annex/Authority pace vs Insane `+20%` Authority) and live-verify across `corrino-dom`, `corrino-fev`, and `corrino-afv`.
2. **Verify other wincons & factions (all 4 wincons enabled):** Political/Governor, Economy/CHOAM, and Domination/Assassination paths across other factions (Ecaz/Vernius/Fremen/Atreides/Harkonnen/Smugglers).
3. **Concentration beyond base-kill & release gate:** evaluate decisive village/field combat concentration after baseline win-rate checks, then run the multi-seed release gate (`tools/revcompare.py`) and a human-vs-AI match.

## Open

### Confirmed open issues

- **Match #64 P2 macro:** CHOAM under-investment during long `active_l2` base-kill campaigns; late Authority hoarding (`>= 250`).
- **Coalition coordination:** Members wait individually on `K + gc >= need` instead of pooling power (`vswait`); `footx pb` omits partner power at the foothold; phase-1 staging claims (65) can block siege picks during long musters; `_bk_split` treats default Conflict as diversion evidence without comparing active fights or arrival windows.
- **Macro & expansion:** Finishing Annexes far from home weigh no home-defense cost; Smugglers can miss `Crafts Workshop` when slots are full (`econ._passive_swap`); free armies can idle in capture mode while Authority < `cm`; `afu stuck` backoff can linger briefly above threshold; `reserve`/`rsv` can starve a DMZ war or over-reserve council votes.
- **Diplomacy, council & trade:** Unplaced rivals can outbid Landsraad first movers; 5-vote deny margins, `CN_TENT_MARGIN` (30 vs `topup` 60), CHOAM bid ceilings (`CH_RIVAL_MIN`/`CH_BLOCK_PX`), and `TR_*` constants are untuned; deniers on different candidates size alone; Governor & Diplomatic Congresses ballots lack surplus cut (`CN_CUT_MARGIN` vs attributes 1104/1105/1142); trade need order (`Influence > Solari > Plascrete > Intel`) may miss key buys; spice-tax `-270 Spice / +2.2k Solari` stock sale is untraced.
- **Armies & untuned constants:** `VP_KILL_D`/`VP_KEEP`/`VP_DAMAGED`, `DEN_*`, `TURRET_H` (1500, no turret-only `sfire` sample), `NEUTRAL_AT` (60), `VAP_*`, and `FGRP_*` are initial guesses; rotation (`ROT_CAP` 150) has no same-seed A/B; vanilla empty idle-selection (`space why stuck` / `nolaunch NotEnoughArmies`) and rapid `unitMicroManagement` Defense cancels remain unexplained; `ocan` (shared-unit Annex cancel) and `elim`/`outro` end-screen stall rows need live reads.
- **Tooling & perf:** Steering product choices (host, model, stances, budgets) and mod-pack packaging (`data.cdb` vs boot patch, stale auto-uninstall); 44 `any` log tags (tag only where useful); watch late `fast8` hook CPU (`threat`/`threat_heal`) and rare vanilla `hxd.WaitEvent.update` freezes; `bcheck argtype` omits `Dyn` -> class params and `Dyn` closures; lower-priority ideas in [CANDIDATES.md](docs/strategy/CANDIDATES.md).

### Pending live verification (by scenario)

- **`corrino-dom`:** Step 29 (`e5f4b64`) audit fixes (see item 1 above); Steps 24–28 (`shipbrain`/`C_Frigate`, `deployunits`, `rignite`/early water/`AdminHall`, `command_conflicts`/`approach_repeats`, besieger-tied peace); `depbase` combat skip & 230 Authority hold, near-home `afveto`/`afield`, Interdiction Zone `opcast`, 15% campaign resupply floor, `bcmem`/`divert`/`fgrp`/`gear` slot-lock & `Imperial Command` timing.
- **`govlead` / `govhold` / `pivot4(-b)` / `choamcouncil` / `diplocase`:** Charter grant (`pilotcheck ok`), Governor pursue/hold/deny (`emit_seat_unbeatable`, `zero`/`block`), Diplomatic Congresses pool/free-vote math, standing-vote reallocation & Imperium Summit `deesc`; `chtx src`, `both sent`, `pdec.s` DMZ vs guard isolation, grace-window timing, `dtru` treason guard (`ForcePeace` -> `dstop`), and `vdec`/`vd` stamping.
- **`choamlead(-cd)` / `spiceshort` / `spicenone` / `goodsshort`:** `chbuy m=bid why=win` on first legal majority (`win blk=0`), `disrupt lim money`, `deny gap cd|pool`, unequal quotes, and silence in domination-only games; goods trading (`tneed` Solari/Plascrete/Intel, treaty-only `tdec`, counteroffers, `proposeTrade`, `dchk`/`treaty_not_unlocked`; [AUTONOMOUS-DIPLOMACY.md](docs/AUTONOMOUS-DIPLOMACY.md)).
- **`killplan` / other factions:** `vplan mode close`/`asm`, `anvil`, `bcrr`, `uhqhold`, `cfhold` attacker pivot under base Cease Fire, own-base `MCeaseFire why base`, kit designation (`bkland`/`bklandx`), joint press (`bkpress jn > 0`), `footcap`/`alift`/`astall`, `kdue` slip, `nrel` truce-to-war, `spos_owned`/`tkeep`/rebel sizing; Harkonnen `InstillFear` (`fz`) & `aup`; Fremen `aimod_vsupc` `PathGrid` pricing & `wslot`; `vheg` scoring & `keepact`; `defdiv`; `build_retreat`/`micro._micro_site`/`common`–`world` parity; `check-opzone`/`check-lardah`/`check-worm`.
- **`assassim` / espionage:** Full assassination rows (`opatg`..`opbuy`) with 0 `trap` & no repeat `opvan` after `cf 1`; peacetime `SendAssassin` without `dwar`; `det` Cell Search cancel only when Solari >= `opsurv cq`; `bdone` & `rdev act cut`.
- **`steered` / adviser v3–v4 & `bench`:** v3 `goal request` (`probe`, `allocateBallot`, council-pause poll) & `roleplay_adviser` (`rpon`/`rpoff`/`rpblk`); v4 delegated steering (scripted then live provider, 0 altered/duplicate actions or leaks): `adopt_session`/takeover/reload, `pledgeVote`, `quoteTrade`/`commitTrade` (`dlead` isolation), `seekTruce`/`keepPeace`/`reviseDecision`, `--chat-port` & `steer/mcp_server.py`; `bench.py --tier enabled` / `revcompare.py`, `vsvanilla`, `modded`, manual human match.

### Coverage still needed

Reproduce each case deliberately; an unexercised branch has no verdict.

- **Factions & units:** Ecaz & Vernius live baselines (`V_Elite`/`V_Hero_1`/`V_Frigate`, `E_Frigate`); `F_Special`/`F_Frigate` (Altar); `H_Frigate` & `A_Frigate`; Smugglers Underworld HQ reserve & denial posts; human seat.
- **Wincons (all 4 enabled):** Political/Governor (`govlead`, `govhold`, `pivot4`), Economy/CHOAM (`choamlead`, `choamcouncil`), Assassination (`assassim`), and multi-seed Domination/Hegemony across all factions.
- **Campaign & macro rules:** Coalition pressure (`BK_SPLIT`), joint attack, urgent attrition, ETA clamp, Corrino Pyre, hero rebuild, air/drone/artillery styles, modded content, water by wind, stall ban, wonder steer, airfield first, `tresv`, Underworld HQ reserve.
- **Armies & micro:** Worn picks, desert chase, disengage vs contests, sabotage timing, resupply loop, rally claims/reach, stealth at our village, anti-air counter, siege memory, far launches after a failed ride, stuck worm plans, concession reopen, capture guard, raid `behind`, Defense gate + doomed stay, capture top-up (`drain` hold), Patrol `there`.

## Ruled out and constraints

- Smugglers' late `trippick` `cst > cap` (164535, 711 rows) is not a reach-rule fault: 700 were Dismantles of renegade bases, 11 the last neutral villages Yein 658 / Eyno 762 off with no stepping stone (a hop costs 200–300 supply against 135–175); `cap` was already the drop-lifted one. The stall was power against owned villages.
- `aimod_owner_pw` does not over-count a village strike's bar: armies past `OWNER_REACH_R` 540 already use the zone table x 0.6, and the owner's real response matched it (164535 Atreides `rally` O-waz M 1.04M vs H 1.12M).
- Manpower as a trade good: its `InitiallyTradable` flag is unset, so a give is refused `Invalid` (`ad927a3`).
- A coalition village strike is level 1, plus a level-2 member in phase 0 only when its foothold chain has no village, the entry bar is unmet and the chain waits on no Authority (`vs_l2`); the base campaign keeps the base: no muster or base strike is ever held for the village, phases 1–3 never enter it. A Pillage of a leader village does not cut its Hegemony (the village stays owned, its workshop runs): the strike takes Annex, else Liberate, else Pillage.
- The CP developments score last for non-Military AI types: only a research request raises the cap.
- Launch patched games through Steam (direct `D4X.exe` can report JIT failures on working builds). Keep every emitted function's frame under `bcheck.FRAME_BUDGET` (128 KB; a 528 KB one quit the game); `MakeEnum` must match the parameter count.
- Use `AIEntityGroup` for ArmyFight and live order scans, not `Unit.aiOrder`. Read contest state from the structure's siege component. Smuggler HQs in hostile zones do not count as home.
- Temporary armies leaving lost fights are deliberate vanilla behavior, unchanged by user choice.
- Do not revive data-only storm avoidance or power-loss cancel constants no code reads. Console `report` is a static audit.
- A main base permits one faction's siege. Direct commands replaced the lead / supporter Raze order (the order-Raze path was deleted `a1410b4`); members muster on their own land because waiting in enemy land drains supply.
- Older campaign runs overestimated arrival power; phase and ring gates differ: check the active gate and travel before changing a ratio; keep field defense distinct from base gun cover.
- The muster entry, exit and go read one reach, `max(Pm, M)` against the go bar (`d5ed795` -> `d06315d`); do not give the exit its own bar (a dead band where a muster could neither go nor leave).
- The hegemony finish counts taxes as a rate (1000 per 25 d) past the listed three; no observed-rate window (read the opening's jumps; replay over 16 archives MAE 0.25–0.33 at 17–25k vs 0.55–1.28; `caf21e9`). A sitting leader at the late top keeps the role whatever the rate ETAs say; accelerate only when our own finish is no later than the leader's (`SELF_RACE` 1.0; an unknown own finish never races).
- Base outranks the village: leader-village presses yield to a live campaign past attrition; only gate-refused armies take a leader village (user). The strike mass bar is `BC_KS_RING_M * sqrt(remaining life)` (damage ~N^2, REVERSING).
- `noRender3d` is removed: no speed gain, it caused the +1860..2456 MB per game hour leak (now +175 MB/h). The slowdown at speed 8 is the game (all-vanilla 7.8x -> 4.5x), our code is ~2.6–3% of wall time. Memory growth is not our decisions.
- `hbad` / `heal-dead` are removed: the producer fix is the slot test of heal, Resupply, strand and muster destinations. Heal `noslot` with allied sietches (no slot on the army's side) is PENALTY only, not a regression.
- Coalition retakes of the leader's villages are not in the leader's `fin`: a siege on another faction's village shows only with vision (REVERSING "Is a siege ... public"); `fin` is one value for every reader. Captures stay in (45-archive replay: `fin` median error ~0 at 20–60 d).
- Diplomatic Congresses: never back a winner whose forced truce ends a war our plan keeps (`01b1003` replaced the open-ballot pick, `e4ffaa8`); never abstain while the leader can win (151125); never read a rival's private plan.
- One owner per army per order stage: `spos` stamps its step and micro yields; the Flee Move owner ends at arrival; the leash owns its occupier. Do not add another writer; fix the owner.
- A captured leader village cuts its hegemony once (600 medium map, +1000 special region; a level, about 15 days of tax).
- The full-village ban keeps its 900 s expiry (173548: `bstall` r 157 <= 1 per village per 900 s at 43 villages, one `rdem`: ResearchHub 1571 -> Marketplace 2100, built within 300 s). Dropping the expiry is ruled out without new rows.
- No link between abrupt defense readings and backward phase changes; no Smuggler micro-None anomaly, unbounded map leak, harvester re-entry into a hot field or missing special-village reach: do not reopen without new evidence.
- Vanilla `isEnemy` is `!isAlly`, so truce partners count as enemies in vanilla Defense groups, worm tests and Action-phase ArmyFight (handled by `dtru`). A pillaged or liberated village is untargetable 20 days. `buyx` "buy Invalid" is vanilla at the CP cap. Offline tests never pin AI choices (README).
