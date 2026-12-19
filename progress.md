# Current work

Behavior rules: [AI-POLICY.md](docs/AI-POLICY.md). Engine facts: [REVERSING.md](docs/REVERSING.md). Commands and
log rows: [TESTBED.md](docs/TESTBED.md). Done items are deleted, not annotated; git log holds the history.
Last checked against archives: `20261217-221611` (build 5930df2, killplan), `211827`, `173548`.

## Status

- 19 December [LLM steering](docs/LLM-STEERING.md). Repair numeric fields, immutable action identity and session revisions first. Then verify a 40-vote pledge for a rival through a losing ballot and compare a changed agenda and unsteered control. No delegated requests observed across 221 archived councils. Test trade preapproval and peace enforcement against every final veto. Live fulfillment remains unverified.
- Built (§6 coalition + CHOAM strategy fix; pushed, checked: bcheck 0 issues both boots at 441 funcs / 341,660 ops, 210/210 + 24/24 tests OK):
  - **CHOAM strategy fix (`fe8957b`, unrun; overturns `08da5e4` `CH_RUN_IMPACT=10` and `9b5e284` 0-share `CH_STAKE` rival capacity, refines `c191387` and `6ed5f51`):** Decompiled `ChoamMarket.computeSharesPrice` / `minorHousesSales` (`f@14253` / `f@14266`) against `102441`/`182515` (194 `chbuy` rows, 187 `why path`, 0 lots even at Harkonnen `free 11676`) and fixed five blockers: (1) replaced `exp(10 * kf)` (+42% overestimate) with two-term engine-derived `chstake.run_cost` (`CH_RUN_MUL 1.0`, `CH_RUN_ADD 150000 / tot`, `1.04–1.13x` exact engine sim); (2) line-2 (10%→30%) supply check uses `openShares + minorHousesShares` (fixing structural impossibility against `targetOpen <= 200`) with `run_cost` + structural run income; (3) `chfin` `dp` counts Minor Houses release (`CH_MH_RELEASE_D 0.015 * tot/day`) and `dm` uses §4-safe public 10-day EMA `chne`; (4) `chcap`/`chtake` counts only active buyers (`>= CH_RIVAL_MIN`) bounded by the contender's own `d`-day horizon and cooldown; (5) `war` reserves `CH_WAR_KIT_SOL` only at level ≥ 2 (`intervene`) and deficit via `solari_carry(persist=True)`. Preserves §3b strict thresholds and §4 visibility separation. Contract tests in `test_choam_strategy.py`. Check live (`normal`, `choamlead`, `choamlead-cd`).
  - **§6 coalition (`c330762`, `8f69c44`, unrun):** `bkcamp/vstrike.py`, `bkcamp/muster.py`, `bkstate.py`, `test_coalition_vstrike.py`. Revalidated `vs_credit` on current village owner, owner/contributor liveness (`get_mainBase`), war with owner, coalition target match, and fresh `VS_MEM` commitment; split strength strictly into `VS_FREE`, `VS_GATH`, `VS_SENT`, and `VS_ARR` (ownership documented in `bkstate.py`); compared feasible arrival windows across intentionally offering partners (`VS_OFFER` + public `aimod_ndland`, uncertain war-only fallback for humans/vanilla AI, re-evaluating solo pre-locks before launch); added bounded pre-launch waiting (`vs_wait_check`, row `bcamp` `vsrel`) with `VS_SKIP` weaker-target reassessment, clean `SPARE_ARMY` release, and `vs_l2`/`REACH`/`GO_DUE`/`MARCH_GO` base-attack preservation. Check live (`normal` / `killplan`).
- Wave 1 live `normal` match `20261219-104702` (`a228b3c`: §1, §2, §3a, §3b, §5 diag): HEALTH OK, Atreides Hegemony win `g6752.3` (20.2 min). **§3a verified live**: `pannex` `BlockedBy(RenegadeControl)` **106 → 0**, throttled eligibility reasons `113` (Yein 48, Nunin 38, Dalval 27), `4` legal Atreides peaceful annexes started. **§2 verified live**: `sfc` (`aid: 1..248`), `sfca` (30), `sdmg` (43), zero false links across 43 `sact` rows (41 neutral + 2 launched neutral while Atreides annexed en route). Cost dropped `tick` 881.7 → 727.9 ms, `bkill` 331.1 → 301.7 ms, `bkcamp` 215.9 → 144.6 ms; `soldis` 12 (Smugglers 0, Harkonnen 8, Fremen 4); 10 Refineries started/done. CHOAM still 0 lots (`186 path` → fixed in `fe8957b`). Recurring warning: Harkonnen `Resupply` cancel/reissue spam (x57/x52/x38/x37/x33).
- Built (§4, §5; pushed, checked: bcheck 0 issues both boots at 441 funcs / 339,251 ops, 298/298 Wave 2 tests OK):
  - **§4 (`77cc2b6`, `e7f89ba`, `410bbfc`, `12c54a3`, unrun):** Separated public Hegemony (`hegfinish.py`: `_scan_captures(pub=True)`, `_peace_ok(pub=True)`, `_exec_public(include_siege=not pub)`, `_live_annex` sight-gating with documented public Peaceful Annexations preserved, no `VH_WEAK` sharing, observable main-base origin, `siege.emit_fc_ratio(pub=True)` returning unknown without `field`/`forecast`/`joint`), `capcontest.pa_near` (`pub=True`), CHOAM `chfin`/`chlim` (uses unreserved `sol`; `_stake_buy` keeps `free`), and `DigestBuilder` `bthreat` (`viewer`/`pub` gating preserving public `victims`/`leader`). Added `test_visibility_separation.py`. Added `cost.count` and timing slots (`pass.bkill`, `heg.fac`, `heg.scan*`, `heg.cand*`, `heg.pw`, `heg.finish`, `hook.field`, `hook.forecast*`) in `cost.py` with zero new shared `ObjectMap`s.
  - **§5 diagnostics (`345a541`, merged `a228b3c`, 32/32 tests OK):** Extended `strategypush.py` (v4) and `ownership_report.py` with shared `attribute_orders` / `attribute_cancels` joining `ocan`, `uleave`, `tkeep`, `stop`, `end`, `wfail`, `tcan`, `dstop`, `dtrt`, `dstat`, and `DiplomaticCongresses` council outcomes; verified on Odnun orders 41342 (`possible_interference`), 55306 (`observed` `unit_removal`), 68572 (`observed` `diplomatic_truce`).
  - **§5 diversion (`7160f49`, `46eba9a`, `bd2e2e3`, unrun):** Added `rules/heal/defdiv.py` hooked in `heal/picks.py` (`_defense_extras` before `pickUnits`, using `allIn` from `pickUnits` arg1; row `defdiv`, `test_defense_diversion.py`). Handles real overlaps between ordinary village Defenses (`!allIn`, `!isMainBase`, non-`rlyc`, non-pillage faction siege) and pre-Action marching `Annex` orders: timely non-march cover check (`fco_t`), late/unwinnable skip, `orders.py`-safe smallest detachment keeping Annex at `SIEGE_FC_ENTER`, else avoidable loss vs remaining Annex value (`ddvc` cache keyed by `AIOrder`, 5 s TTL, membership rechecked, cleared on `ACTION`/empty; `board.py` stays observational). Also fixed `campaign_probe.py` `i32` `SDiv` truncation to match HashLink.
- Baseline `20261219-102441` (`normal`, `1a8a333` incl. (214)-(218)): HEALTH OK, Atreides Hegemony win `g6753.0` (19.8 min; 20k: Atreides `g4550.1`, Fremen `g4670.1`, Harkonnen `g6030.0`). `(218)` worked: `soldis` 38 -> 17 (Smugglers 36 -> 2, Fremen 15), 7/904 neg-Solari snaps, 9 Refineries started/done; `(216)` `rpass` 10. Pre-Wave-1 baselines: 106 `pannex` `BlockedBy(RenegadeControl)` (Aynha 49, Eygah 36, Yein 21), 45 historic `sact`, 0 CHOAM lots bought (187 `why path` / 7 `defend` even with Harkonnen `sfr 11676` and Atreides `sfr 9366`), `cost` rows 2-111 mean ms `tick 881.7`, `bkill 331.1`, `bkcamp 215.9`. Notable warning: Harkonnen `Resupply` cancel/reissue loops at Alif-sud (x30) and Eshsud (x26).
- Built (§1, §2, §3a, §3b; pushed, checked: bcheck 0 issues both boots, 795/796 tests OK with `test_wormtest` blocked only by running baseline D4X):
  - **§1 (`a1c6567`, `06db548`, `e760c30`):** `bench.py` freezes resolved setup + effective settings (normalized `aiDifficulty`, ignoring `_doc`/`name`), checks runtime binding (`game_build`, `revision`, `dirty`, `pack`, both boot hashes, steering; `logarchive.launch_record` / `mod.capture_launch` now record `BASELINE['steam_build_id']`), preserves failed/retried attempts, quarantines duplicates/mismatches/unbound/steering/damaged runs **before** choosing the horizon, counts crashes and clean timeouts per revision (null reward), and adds `bench.py compare MAT_A MAT_B`. `benchmetrics.py` adds `compare_by_seed()` (within-seed aggregation before across-map uncertainty; `<5` maps exploratory). `pilotcheck.py` derives mod vs vanilla from installed `VANILLA_FACTIONS` switches, verifies `set_isAI` activation transitions, flags mod-only events on vanilla seats, and separates empty engine-supplied overrides from first observed stocks.
  - **§2 (`e4590e7`, `25c9a54`, diagnostics only, unrun):** linked siege forecasts to launched orders (`forecast.py` removed place-keyed `sfo`/`sft`/`sfa`/`sfv`/`sfm`/`sfq`, kept synchronous `fco`/`fco_t`/`fct`/`fct_raw`/`fcp_*`, added `fcseq`/`fcpend`/`fcord`/`fcsao`/`fcsdo`/`fcsab`; `siege.py` assigns `aid` at gate 1d and logs `sfc`/`sfca` even when throttled with `Trap`/`EndTrap`/`Rethrow` pending clear; `join.py` carries `aid` and snapshots `sel`/`nsel`; `inject.py` pops pending in `_order_before` to isolate nested `addOrder`, binds on matching actor/target/action, clears on `stop`/`end`; `sdiag.py` reads by order in `sact` with `sel`/`apw`/`nmiss`/`miss` and nullable absent fields plus separate `sdmg` for first damage, and `oid`/`aid`/`cid` on `sfire`; `bkcamp/raze.py` adds `cg` to `raze`/`direct`; `logschema.py`, `scorecard.py`, `LOG-CONTRACT.md`, and `test_forecast_link.py` updated). Check live: `sfc`/`sfca` -> `join` -> `order` -> `sact` (`lk: true`, `fgt`, `sel`, `apw`, `nmiss`) -> `sdmg` -> `sfire`.
  - **§3a (`383a35b`, `bd84548`, unrun):** added `tools/rules/annex/eligibility.py` (`TARGET_BLOCK_TRAITS`: `RenegadeControl`, `Devastated`, `NukeDevastated`, `Abandonned`, `FreedforAll`; `PEACE_BLOCK_TRAITS`: `HostileVillage`, `Storm_Village`, `Storm_Village_Reduced`, `Ecaz_Sanctuary`, `CBattle_Summit_Signature`; verified identical in `data.original.cdb` and `data.effective.cdb`). Applied before ranking/budget/engine call in `pannex_fallback.py`, `pannex.py` (`check_owner=False`), `annex/pannexreach.py`, and `hegfinish.py` (`_peace_ok` via `_pannex_holder` + `emit_peace_block`, `VH_FREE` excluding dual-blocked non-executing villages so `_tail` cannot extrapolate them, candidate loop & `guess` separating military vs peaceful routes, `_live_annex` untouched; `cost` computed once before `mil_ok` branch). Added `tools/test_capture_eligibility.py`. Check live: zero `BlockedBy([ETrait(RenegadeControl)])` refusals in `pannex`, throttled eligibility reasons still emitted, `u1..3`/`pu1..3` followed to ownership.
  - **§3b (`59352b1`, unrun):** strict CHOAM bonus threshold completion predicate `bonus_min` = `floor(total × num / den) + 1` (matching `ChoamMarket.updateFactionBonuses` `thresholds[i] < ratio`, equality = 0 stacks) shared across `chstake.py` (`line_cost`, `hoard_target`, `path_check`, `plan_stamp`) and `choam.py` (target selection, purchase, maintenance, strict lot cap priced on actual quantity sent). `bid` (> 50% strict) uses `WIN_FRAC = (1, 2)` with `want > 0`; `route` (45%), `block`, and `Corrino` stay distinct motives. Added contract tests in `test_emitted_sections_run.py`. Check live (`choamlead` / `normal`): `chbuy`, `chtx`, active bonus, `chplan`/`rchoam`, missed taxes and recruitment.
- 19 December review of a04df75. [AI improvement plan](docs/AI-IMPROVEMENT-PLAN.md) covers the benchmark difficulty mismatch, order-level forecast attribution, blocked captures, CHOAM thresholds, visibility and mission conflicts. Documentation only. The next unchanged `normal` run still needs to check (214)–(218).
- Pinned build 26892463. A match runs only through Steam; close the game before `testbed`/`install`.
- Pushed 1666380 (checked: bcheck incl. `chain`, opzone, suite 770 OK): Built (214)-(218) from `182515`, all unrun. The
  loop stopped 2026-12-18 at the user's word: the next `normal` match checks (214)-(218); the 182515 findings not built
  head "Open: seen live and wrong".
- Pushed 07c724c (checked: bcheck incl. `chain`, opzone, suite 769 OK): Built (212)-(213). `182515` (normal start,
  Normal AI, 07c724c): ran past g 66 ((213) holds); Atreides won by Hegemony g6751 at 29882; Fremen 27599, Harkonnen
  19100, Smugglers 18281 (20k: Fremen g4540, Atreides g4660). `soldis` 38 (Smugglers 36, Harkonnen 2; 164535: 150).
- Pushed 85283c0 (checked: bcheck, opzone, suite 767 OK): Built (200)-(211). The `normal` match exited silently at
  g 66 (172756, 173139): the building-score chain's summed frames, (213).
- Pushed eb7e553 (checked: bcheck, opzone, suite 767 OK): Built (181)-(199). `164535` (normal start, Normal AI,
  eb7e553): Atreides won by Hegemony g7064 at 29902; Fremen 24201, Harkonnen 22844, Smugglers 19839 (20k: Fremen g4670,
  Atreides g4860, Harkonnen g5290). No `opatg` race row and no `opatk` all match: (199) never started; `opbuy` `cand`
  empty in all 236 rows. Built (200)-(211) from it. Open: Harkonnen's Oppression gap (`oppcand`, (212)).
- Pushed ec674c5 (checked: bcheck, opzone, suite 761 OK): Built (150)-(180). `153731` (normal start, Normal AI,
  ec674c5): Atreides won by Hegemony g6751 (144005: g7502) at 29829 with Fremen at 29861 (the consensus leader since
  g6550), Smugglers 18341, Harkonnen 16100. Arrakeen: one sustained attack 87:05-88:55, 1 point of damage. Found: no
  village of either racer captured or liberated from g4380 (zero Liberate orders; late `raid refuse ready` mostly the
  supply check, right against the engine price: 6368e15; `_village_leg`'s 0.35 against the engine's ~0.75 cost no
  foothold, Nunin's `arace` n 0 was distance, c30d7a4), the trailers targeted only the ETA leader Fremen and kept
  treaties with Atreides to g6500 while selling it 910 Influence; Fremen's Gur-nun siege launched at M/H 1.06 then
  waited 85 s in the ring; a vanilla ArmyFight took 5 armies off Atreides' Eyno capture; Fremen's Arrakeen go lost 4
  armies to a strung column and a `kfbad` abort on ready-only power; net Solari ~0 for all (Harkonnen no Command Post,
  Authority at its cap 39% of snaps); (171) Defense still ended within 1 s 5 times, `dquiet` while Tabr lost HP; (155)
  Manpower give untradable; (176), (178), (180) did not convert. Agents on: each of those, the passive-unlock research
  gate, uncast held operations, the workshop's FuelCell delay.
- Pushed d11fa3c (checked: bcheck, opzone, suite 760 OK): Built (148)-(149). `144005` (normal start, Normal AI,
  d11fa3c): Atreides won by Hegemony g7502 (19.9 min; 140258: g7559). Arrakeen HP 100 -> 98% (two windows); Atreides
  ended on ~20.5k free Solari, Harkonnen 287, Smugglers 14. Built (150)-(169) were not in it. Found: the Resupply /
  capture overlaps are one vanilla loop (a prio-10 main-base Defense on rebels near the base, `removeUnit` on every
  lower order, ended Success by its own termination 0.5 s later; it took 18 armies off Harkonnen's Aynha capture at
  112:40); Atreides' main base filled with Military buildings at the unit cap (LandsraadQuarters / CouncilChamber
  refused NotEnoughSpace); Harkonnen's Refinery reservations froze ~1200 Plascrete for ~3900 s; CHOAM techs researched
  with no stake; the `bstall` streak never expires; 1-3 operations cast per faction with Intel idle.
- Pushed 2b36dc6 (checked: bcheck, opzone, suite 760 OK): Built (131)-(147). `140258` (normal start, Normal AI,
  2b36dc6): Atreides won by Hegemony g7559 (20.2 min; 125938: g7504). Atreides ended on 9.7k unspent Solari (125938:
  20.5k); snaps with Solari below 0: 34 of 1012; Smugglers 32 structures. Seen at once: 20 `bcamp act vstrike` rows, Arrakeen
  HP 100 -> 99% (one attack window 117:00-120:55); Smugglers never took Atreides' Hay-ur (id 1239, 177 from Arkanim) after
  g4918, `sfc` fc median 49%, user: "they could have at least liberated idk, the atredies were far off their territory
  too close to smugs". Verdicts on the Check lines (the build had (131)-(147)): worked (132) no sale loop, (137) for the
  finisher, (142) Atreides' Command Post g3631, (143) the black market call
  pays, (145), (146) (`pannex` Success Mim-kus g5490); not reached (131) (no Governor on any agenda; c13 would open g7800),
  (133) (0 `cfire` rows), (136) for Harkonnen; wrong premise (139) (Smugglers `watn` 44 -> 101, Fremen 92; user: "100
  is ridiculous number, people in real games are fine at 25 water, even far off the map"); partly (134) (lead clicks unpriced, Judge blocks buys), (135) (Harkonnen
  at 500 through a Tuoin cancel loop), (140) (two members on one village: one besieger per village, `tcan w 7`), (144).
  Mechanical: `build_ddclean` -> `rules/ddclean.py`, `build_pcdump` -> `rules/pcdump.py`, strat.py header trimmed
  (rule-size limit).
- Pushed 689d0d3 (checked: bcheck, opzone, suite 745 OK): Built (114)-(130). `125938` (normal start, Normal AI,
  689d0d3): Atreides won by Hegemony g7504 (20.5 min; 112940: g6881). Final Hegemony Atreides 29.1k, Fremen 22.5k,
  Harkonnen 22.1k, Smugglers 21.3k (112940: Smugglers 15.9k). Snaps with Solari below 0: 3 of 1004 (112940: ~230);
  Smugglers 34 structures, `spp` 238. Seen at once: 0 `vstrike` rows (the coalition never struck the leader), Atreides
  ended on 20.5k unspent Solari. Analysis agents read it against the Check lines of Built (114)-(130).
- Pushed c563968 (checked: bcheck, opzone, suite 732 OK): Built (92)-(113), the testbed `aiDifficulty` knob and the
  realistic `normal` scenario (the game's own start, Normal AI on every seat, all victories). `112940` (normal,
  c563968): Atreides won by Hegemony g6881 (18 real min); Fremen / Smugglers in debt, Authority idle at the 500 cap;
  its findings are Built (114)-(130). The Check lines of (92)-(113) are in the block inside the 689d0d3 line above.
- Pushed fa15e6b (checked: bcheck, opzone, suite 717 OK): Built (81)-(91), the frame split, the probe stubs. `100309`
  (killplan): Atreides won g3089. Not taken: late Crafts Workshops (tuning). The denial `need` prices a running capture
  (`dn_run`): Run-riyah's 117 short was our own siege skipping the cost test (the Sadnih fix; it landed by `footalt`).
- Pushed 9684599 (checked): Built (66)-(80). `091121` (killplan): Atreides won g3946, no strike reached Arrakeen.
  Frame: `_arrive_gate` is emitted once per flag set (`aimod_agate_*`, `bkcamp/shared.py build_agate`, built in behave.py
  after `ndland`; the probe runs it, `Probe.agate`, smoke `test_agate_runs.py`): `build_bk_campaign` 16810 -> 13506
  registers (bcheck budget 16384). Built (81)-(91) in 100309, checks still open: (83) aac24b5 `cfire` why gauge /
  pivot / noalt with `pr%`, `walk`, a `pivot` then a pick on another village (not reached; (103) extends it); (84)
  a96dac3 `footx` `nl` vs `ms`, `footcap` step, `footann` (`nc` 0 with `nl` > 0 = the water reach is the limit); (85)
  e800bce no `bkden` with `footx` target none, Annex orders land ((104) extends it); (88) 56899c6 `cnact`
  DiplomaticCongresses picks the weakest member, `dstat` War -> Peace is that member's; (89) 514ce0a `raid start` on
  `pu1`-`pu3` villages and on neutrals near Atreides outside phases 1-3 ((101) extends it).
  Built (218) (6057b34, unrun; refines 04b9100 and 07f451c, keeps (210)'s persistent shed and (212)'s debit; replaces
  (210)'s filler rule): one lasting carry. `solari_carry(lasting=True)` leaves a stock above 0 out (a debt still
  counts); `upkeep-pick` (every building kind) and `sol-recruit` read it, one-time costs keep net + stock / 10. A pick's
  upkeep is net of its own Spice income: a Spice is worth the CHOAM rate (data 1.5-2.5, middle 2), a harvester makes 25
  a day, so a Refinery (12 upkeep) funds itself and is admitted at any net (REVERSING "Spice exchange"). 182515
  Smugglers: 127 Refinery vetoes g913-g6425 (`esteer` why `carry`, `spp` 28 vs 55-77), a 10-unit burst on a 607 pillage
  stock at `soln` -23 (g2300) shed at g2500, RecruitmentOffice / DataCenter on stock at negative `soln`. Check: no
  `esteer` carry on a Refinery, Smugglers' `spp` >= 55, no recruit burst after a `hadd` VillagePillaged, `snap` `sol` <
  0 for short.
  Built (217) (efbdd0f, unrun; refines a383747's hold, 1be14e2 / c563968's main rank): Plascrete goes to a waiting
  `Main_*` pick before a flat bonus. The hold compares a pick's worth (map `tdv`: a battery is vanilla + `STAND_BONUS` x
  at-war power share x uncovered share, an Airfield vanilla), not its flat +100; `turret` / `rhold` gain `dv`.
  `econ.RES_CAPPED`: Manpower output counts only the room under its cap. `_spend_table` exempts a producer that pays its
  cost back within `RESERVE_DAYS` (PlascreteFactory). 182515: Fremen's Main_ResearchCenter waited 2342 s while 9
  front-village batteries took ~1350 Plascrete; Atreides built 5 Recruitment Offices at Manpower 300 (served build
  requests, `addBuildRequest` / `doAddBuilding`; a request queued before a record still goes up). Check: `rhold` battery
  `dv` below `hs` while a `Main_*` `rwait` stands, no office `bstart` at `mp` 300, a PlascreteFactory `bstart` while
  `rwait` `rs` is Plascrete, `Main_*` waits under the 2342 / 2220 s baselines.
  Built (216) (9357ab5, unrun; extends a840ef3): research cuts the Crafts Workshop unlock development from vanilla's
  score map (RR_W, as the CHOAM cut) while no special-region village is owned or lands within RR_PASSIVE_SOON days; the
  passive request and the cut share `_passive_live`; row `rpass` (f, live, on change). 182515: Harkonnen's vanilla pick
  took Symbols of Authority (403, g4251-4886) with no special village all match. Smugglers' Valuable Trinkets
  (g2224-3069) was legitimate (Hay-ur special, owned g2210-~3900). Check: `rpass` live 0 with no special village and no
  SymbolsOfAuthority `rdev start`; `rsteer` req 4 only at live 1.
  Built (215) (93526f1, unrun; refines 675967c): `bkill.py` `NEAR_D` 45 is removed. A Hegemony contender strictly the
  nearest real finish at <= NEAR_RATIO 0.75 x the sitting leader's days is crowned at any distance after `NEAR_HOLD` 180
  s held without a break. 182515: Atreides 74 vs Fremen 105 d at g4720 (0.70), 62 vs 98 at g4970; the cap kept Fremen
  the leader g4430-5470. 231522's flip was the position overtake (`OVERTAKE_K`), not this rule. Check: `bkill act
  leader` / `rival` follow the nearer finish ~180 s after the ratio holds, no flip within 600 s, `dlead` and `bcamp`
  `tf` follow.
  Built (214) (6e63a21, unrun; refines 2576b22 / Built (200)): racer assassination counts paid Intel as sunk. 182515:
  Fremen bought the Assassination at g4917; `asnrace.emit_need` still counted 600 Intel (87 d vs eta 74), dropped the
  target, and the mission sat held ~1700 s unused (`opatk` 0 rows). `paid_intel` takes the start's 500 (mission held or
  running) and the cells' 100 (InfiltrationCells held / started, or cells placed) off the gap; the Intel bank in
  buying.py reads the same need. `mission_present` is shared with buying's Cease Fire test. Check: `opbuy`
  Assassination, then `opatg` race 1 with no `asnskip` why 2, `ophold` held -> started, `opatk` start / prog / done.
  Built (213) (e0837ee, unrun): the silent game exit about 5 real s into `normal` at g 65.6 / 66.0 (172756 and 173139,
  the first building pass; no exception, dump or Windows event) was the building-score wrapper chain's summed frames:
  each wrapper keeps its frame while the inner one runs (reserve-hold > turret-steer > airfield > wonder > main-rank >
  auth-build > econ-score > spice-first > uhq-ext > vanilla). main-rank unrolled one body per `Main_*` kind (78 KB) and
  d0ff069's `reach_days` took it to 115 KB, the chain from ~160 KB (ran) to ~197 KB (quit); every single frame stayed
  under bcheck's FRAME_BUDGET 128 KB. Now main-rank emits one body per (cost, use test, Command Post) group (20 KB,
  chain ~102 KB), and bcheck `chain_issues` fails the build when the frames along a nested call path of appended
  functions pass CHAIN_BUDGET 160 KB (REVERSING "Stack chain limit"). Check: a `normal` match past g 70.
  Built (212) (6ce87ba, unrun; refines (210)): `sol-buy` (`build_sol_buy`, `rules/solcarry.py`) wraps the
  `Structure.recruit` call in `AIUnits.buyUnit` and, on a Success, debits the unit's `Faction.getUnitResUpkeep` (Solari,
  after the Command Post cut) from both Solari means at once. A queued unit's upkeep reaches `getCachedResNetProd` only
  when its training ends, so 164535's Smugglers burst g3518-3611 (5-6 recruits) all passed `sol-recruit` on a stale net
  and `sol-balance` later shed 10 units. Row `oppcand` (`rules/oppress.py`): Oppression scoring found no village, `n` =
  villages vanilla let through (0 = the Ended-stack cap, MaxEndedStacks 2; > 0 = none over MinimumScore 60). Open: why
  Harkonnen cast no Oppression g4494-4679 (`vo` 2 -> 0, net +39 -> -108); its rows cannot tell the stack cap from the
  score. Check: `solgate` carry falls within a recruit burst, no `soldis` of a unit bought in the last 100 s; `oppcand`
  `n` between two casts.
  Built (211) (cbe510d, unrun; refines (180) 7662e59 / 031182d): leader ballot after 164535. The target's reach is its
  whole spendable bank less its ballot there (Malus too): Atreides' tentative 583 on CouncilJudge c9 was cut to 93 after
  `lost` removed the trailers' No. A ballot is cast when the margin is within `lim` + `pool` (`councilden.py`: the room
  the other uncommitted factions have above their public idle line); the Influence our other ballots pay is off the
  line. Agenda passes by stake: `LEAD_DENY` (CouncilJudge / CouncilEye / WaterSellerUnion while the public leader is the
  sole candidate and not Governor-eligible) first, then ArchitecturalSurveys / VehicleRegulation / the Bonus votes, then
  the CHOAM Malus only against a CHOAM holder. Data: each first election gives +20 Standing and 2000 Solari; the first
  charter is the Governor prerequisite. The trailers' payable 52-320 against the leader's 500-600 bank leaves most
  denials uncovered. Check: `cnact` `lead` `ch` `deny`, `pool`, `want`.
  Built (210) (0016c90, unrun; refines ce9ada4 for the shed only): `sol-balance` sheds on the persistent net
  (`solari_carry(persist=True)`, the higher of the 10-day and 3-day means); every spend keeps the lower. 164535:
  `sol-balance` disbanded 38 Fremen / 56 Smugglers / 56 Harkonnen units (30-50% of each one's Manpower income), e.g. 14
  Harkonnen units at g4676 on a ~120 s `soln` dip (+39 -> -108 -> +42, stock -9). The carry vetoes were not the cause
  (vetoed picks scored 0-24, Plascrete at 300-800, the one valuable Refinery was built). Check: `soldis` counts well
  under 38 / 56 / 56, none after a recovering dip, `snap` `sol` < 0 never longer than ~300 s, `mp` > 50 more often. Net
  swings (REVERSING): `getCachedResNetProd(Solari)` is unsmoothed production less consumption; Harkonnen's +39 -> -108
  -> +42 was its own Oppression income lapsing (`econ` `vo` 2 -> 0, no cast g4494-4679), Smugglers' g3518-3611 slide was
  recruit upkeep. `upkeep-pick` judges a filler (a kind the value model does not price, not `Main_*`) on the structural
  net alone, so a one-off stock no longer admits a lasting upkeep (04b9100; refines 07f451c; 3 of 28 filler picks passed
  on stock). Recruit lag: (212).
  Built (209) (2f1a370, unrun): Harkonnen's three power collapses in 164535 (g4676, g5618-5666, g6276-6354; snap armies
  19 -> 5, 20 -> 9, 15 -> 1) were `sol-balance` sheds (`soldis` 14 / 15 / 19), not fights, worms or desertion (`mdead` /
  `odead` 0 / 1 / 2); the Defense / hunt orders ended Cancel n 0 because their members were disbanded. `sol-balance`
  credited a refused `Unit.disband` (unit 74645 four times while in a fight), so the structural net read -4..+7 while
  `soln` stayed -65..-102. Now it credits only a Success and moves to the next candidate; `soldis` has `r`. Check:
  `soldis` `r` 1 on every credited row, a refused id not repeated.
  Built (208) (f4eceff + df57297, unrun; refines cc8f8b5's strike pick): in a village-strike pass a neutral village, a
  leader village and the running capture stay muster candidates whatever their direction from V (`vs_open` skips the
  `ng` direction gate of a96dac3, which defines a step toward the base); with V refused they rank after V by Hegemony
  weight (`vs_rank`). Base campaign unchanged. 164535: Eyno (neutral, special region) absent from Harkonnen's passes
  g6795-6825 though its bar (~225k) was under `pn` 673k; Fremen's Sablat capture (K 648k vs H 295k) dropped for Mimwahad
  g5500-5515. Ruled out: `aimod_owner_pw` over-counting the strike bar (Atreides' `rally` O-waz g5592 M 1.04M vs H 1.12M
  sent 6 armies). Atreides' g5005 muster "n 1" was the kit wait, (202). Check: after `footx` why 5 on V a `footcap` /
  `footgo` on a neutral or leader village not nearer V than staging; a running capture not replaced by `vstrike`.
  Built (207) (3c8df3d, unrun; refines (161) c244bcd and (198) 1c456af): neutral villages launch at the launch bar
  (`emit_fc_bar`: SIEGE_FC_ENTER 1.2, 0.75 for the finishing Annex) in `join.py` steps 2a / 4 and `annex/powerdrop.py`;
  SIEGE_KEEP_BAR stays the bar a running siege keeps. 164535: neutral Annexes launched at `join` M/H 0.75-0.91 lost
  armies or the order (Shatar 11 -> 4, Hay-ur 12 -> 5, Arkanim 7 -> 4, Eshsud 10 -> 7, Pelesek cancelled after 82 s,
  Alifras after 44 s): `join` H is the armies that can come in 90 s plus militia (240-550k where `sengage`'s militia
  read 40-65k). Step 2a tops up from every supply-checked candidate first (Pelesek had 6 left). Check: no neutral `join`
  / `sgo` below the bar, no `sweak` with `cand` > `sel`, fewer neutral Annexes losing >= 3 armies. The power drop judges
  a neutral candidate as the launch does (ad5175d + 7180af7): their side over `siege.NEUTRAL_FC_T` 90 s (= JOIN_FC_T),
  ours the whole fieldable pool at any distance (`emit_fc_ratio` `pool_t`); enemy villages keep the 280 s Annex window.
  `apower` carries `kfc%`, the best kept judged ratio (LOG-CONTRACT declares the row): `kfc%` >= `bar` means a payable
  village was kept.
  Built (206) (4a50e5e, unrun): a contest of our own besieged village (`dwn`) enters at DEF_HOPE_IN x their side /
  terrain (parity, as the floor, sizing and forecast already were), not ENTER; M and the force count `aimod_dfree`
  armies (life >= PICK_LIFE, a Resupply order not busy). 164535: Fremen's Gur-nun `hunt nogo cneed` at M 652k vs H 652k
  (need 1.154 x H), Resupply / refilling armies uncounted, lost by Liberate; user: "just standing still when my base
  drops substantially or avoiding combat if enemy is too strong can bring me to a loss". Check: no `cneed` on own
  villages with M >= H / terrain; `hunt start` n / Ms with refilling armies; no `abort weak` / `supply` within 30 s.
  Engine: `checkUnits` gives Resupply only to an army with no order of priority >= 1, and the contest is priority 5, so
  its members are never pulled. The running objective check (`running.py`) mirrors the start for our own villages
  (`dfree`, DEF_HOPE_IN; 5f34cae).
  Built (205) (181c007 + fba7337, unrun; re-tunes c563968's RESERVE_DAYS for Main_Command, refines 76488ec): at the CP
  cap (net CommandPoint below the cheapest unit's upkeep) the Command Post is ranked and recorded with the days left as
  horizon (`mainrank.reach_days`, reserve writer). 164535: first Command Post g3186-3893, `cpf` 0-2 from g917-2300 and
  no `rwait` for 1500-2000 s (1000 Solari is 20 days only at +45 a day); Plascrete-only fillers with 10-20 Solari upkeep
  kept lowering the net. Net <= 0 stays out of reach. The structural net is `getCachedResNetProd` smoothed (no missing
  term); `bstall` now logs it (`sn`). A refused pick ends its build pass (one weighted pair per `checkBuildings`).
  `econjoin` MissingResources is r16 (41 = ConstructionInProgress). Check: `rwait` Main_Command `left` > 20 at the cap,
  no Main_Command `bstall` with `sn` > 0.
  Built (204) (e5828df, unrun; refines (154) / (186)): `hegfinish._scan_captures` takes a village as a capture slot only
  if the faction's power passes the launch's test (enemy village at the gate bar, neutral at the launch bar, besieged
  refused; Peaceful Annexation and a live order exempt; one verdict per village per scan, map `vhweak`). 164535:
  Fremen's slots sat on 1.1-1.9M villages (`c1` 1 day ~1100 s, `fin` 6 vs `fin0` 63, Hegemony falling), so the others
  read a phantom racer and Fremen chose `accelerate`. Check: `vheg` `fin` near `fin0` for a weak faction; `vdec` levels
  and `dwar` / peace refusals toward it.
  Built (203) (8b70a98, unrun; refines 01b1003): Diplomatic Congresses race term (`rules/racewar.py`): a racer is `bkl`
  or Hegemony >= 18000; a war a win ends with a racer on a side costs 1 for every voter, and `aimod_cgwar` keeps a
  non-racer's war on a racer unless its structure is besieged. 164535 c8 g4801: Harkonnen won on the Minor Houses 49 to
  16 and its wars with both racers ended until g5140 (`bkl` null, leader named g4940). Check: trailers' `cnact` `ch`
  agree; no trailer-racer `dstat` War -> Peace unless a racer won or a besieged faction voted.
  Built (202) (526257a + 36141bb, unrun; refines 30c9fd9 / 590cda3d / ff3cc3d): the base-kill kit (Defense Breaches
  `MDefenseSabotage`, `MAdministrativeBurden`) is bought and given a slot only when the strike is due
  (`designate.kit_due`: the kit gate waited on it within KIT_DUE_T 90 s, map `bckwn`, or the go runs; Atreides under
  `own_base_siege` not due); otherwise the kit reserve keeps Cease Fire. 164535: Atreides bought Defense Breaches at its
  first 500 Intel (Pm 110k of bar 703k), held it 29 days, Cease Fire never affordable. `opbuy` is also written on a
  changed offer (30 s) with `due`. Fremen's go-bar drop g5385-5475 was Atreides' defense reading rising (D 850k ->
  1.0M), not the kit. Check: `opbuy` `due` true only after a `kitwait` or in a go; no `kitdrop` while `due` false;
  `MCeaseFire` in `cand` at 500 Intel.
  Built (201) (a845ebd, unrun; completes (190)): `_leader_gate` ran the racer-by-state test only when the buyer was not
  our `vtgt` / nearest finish; a response of accelerate / lead / none on that target ended at the response check.
  164535: Fremen (accelerate, tgt Atreides) sold Atreides 50 Influence at g6020 (no `dlead`) while trailing 22646 to
  24711. All three paths now fall to the racer test. Check: no `dsend` after a `dlead` `dn` 1 `rsp` null row.
  Built (200) (2576b22, unrun; refines (199)): the racer assassination as a plan: candidates `vtgt`, `vtg2` and the ETA
  leader; the run length at the live difficulty's resend threshold (`Const.fValuesCache`, 25.4 days at 0.4, 23.1 at
  0.5); `buying.py` holds back ops that would push the Intel need past the racer's slack (Cease Fire, Cell Search, the
  kit and the Cells / Assassination chain exempt); row `asnskip` (why 1-4, eta, need, ag, intel). 164535: no `opatg` /
  `opatk` all match. Check: `opatg` or `asnskip` on every racer decision, then `opatk` start.
  Built (199) (8bebe76 + 97cc114 + d6ab707 + 2545a1c + ff56e05 + 08c4de6, unrun): assassination of a racer (user: "you
  can be at peace and use assasins for assassination"). A faction whose decision names a racer to 30k (`vtgt` / `vtg2`,
  any AI type) takes it as target (`opsbrain/asnrace.py`, map `asnt`): agents go to its Faction category (agents.py
  `AG_ASN`), Cells / Assassination score above the loadout, and they may spend the Cease Fire reserve while our base is
  not under siege. A treaty partner's assassination is no betrayal (flags 37 bit 3). Engine (REVERSING): progress per
  day = 1 x our agents x `factor`, cap 50; the target's counter-intel agents decay the factor, an assassin sent into a
  target village resets it to 1, and vanilla's `checkAssassins` already sends one below its difficulty threshold. So the
  run is 16.7 days at full rate, 33.6 at the slowest resend threshold; counter-intel slows it and never stops it (an
  earlier read of a cap was wrong, user-corrected). `asnstop` cancels and blocks the racer (map `asnx`) only when even
  the full rate cannot finish before the racer's finish (`bkdh`); a run that lost its last cell keeps the target and
  buys again. The target's counter-intel count is not visible to a player, so the pick does not read it. Check: `opatg`
  with race / eta / need, `opatk` start / prog bands / done, the bands recover after a dip (resend); `asnstop` only with
  a short `eta`; after `opatk` cancel `ic` 0, Cells / Assassination again in `opbuy` cand.
  Built (198) (1c456af + 8625e20, unrun; refines (161) and (169)): siege-join step 2a tops up a neutral village that is
  still below SIEGE_KEEP_BAR x its side after the near top-up, at any distance, from the step-0 supply-checked
  candidates; an empty vanilla pick of a neutral village is fielded by step 2a alone (`sweak` empties it only below the
  bar). 153731 Sablat g4491-5323: `cand` 8 `sel` 4, `sweak` M 117k against H 308k; g4766 `cand` 5 `sel` 0. Not a muster
  hold: home Defense fought and Resupplied, the base campaign claimed ~51k of ~365k. Check: a neutral siege's `sweak` M
  reaches the bar while `cand` > `sel`, no empty pick with candidates left. The bar is the launch bar since (207).
  Built (197) (ce1d1e3, unrun): `footsg` logs the stack's supply at the ring (`su` / `sm`) and BC_VIL_ARR (`via`);
  LOG-CONTRACT declares the row. Check: whether `su` against `via` is what decides `_village_leg` 0.35 (the 153731
  follow-up of (193)).
  Built (196) (76488ec, unrun; refines 112940's c563968 / 638d791): the reserve record follows what a building buys
  (153731). RES_VALUE prices `CommandPoint` (10, target 4, bank 0), so the Command Post at `cpf` 0 outranks the Fusion
  Plant (Harkonnen `rwait` sc 143-155 vs 58 all match). Reachability (reserve `pay`, `authbuild._wait_days`) divides by
  `reserve.reach_net`, the structural Solari net, so a minus pass no longer unranks a pick the income pays (Smugglers'
  Main_Command `bstall` at `soln` -118..+60). A shortfall within other picks' reservations (`getReservedResources`) is
  no wait (Atreides' FuelCellFactory short by the Refinery's 400). Check: Main_Command `bpick` / `rwait` at `cpf` 0
  above the Fusion Plant; no `bstall` while the structural net is > 0; no `rwait` whose `q` is inside `rp`.
  Built (195) (716ec03, unrun): a Supply Drop is the first op want while a payable Annex that no army reaches is
  dropped, for a faction without Peaceful Annexation (`annex/dropwant.py`, map `sdwant`, SD_WANT_T 120, read by
  `opsbrain/loadouts.ops_scores`). 153731: Harkonnen sat at the Authority cap from g4200 (Authority has no other sink:
  data scan), Pelesek `trippick` cst 184-261 against cap 163-168, 96 `nolaunch NotEnoughArmies`, no drop bought all
  match; the rivals' villages were off limits by Peace with Atreides g1581-6510 ((186) / (190) now press the racers).
  Sablat g4380-5361 (Annex pick `cand` 5 of 16, `sweak` M 117-140k against H 308-356k, Atreides took it): (198). Smoke
  test a5fd25c. Check: `opbuy` MSupplyDrop then `sdrop` rows for such a faction, `trippick` no longer drops the armies,
  an Annex order on the village; no drop for an unpayable or reachable one.
  Built (194) (bf4df55, unrun): the muster's partner-siege test (`fsv`) runs before its attrition exit, so a strike
  whose pick yields to a partner's siege (`footx` why 1) keeps its armies at V claimed and backs that siege (`vs_back`,
  which never ran under attrition before). 153731 Atreides at Eyno g5640-5670: nobody claimed, the claims lapsed, a
  Patrol took the armies, `jc` 0. Check: after `footx` why 1 on V, `foot` rows and `vs_back` ArmySieges, no `ownrel`
  order prio 10 on the armies at V.
  Built (193) (38870f1, unrun; narrows 50cb50c's BK_SPLIT scope, refines (182)): Gur-nun 153731: the launch read
  Atreides' H as 602k and the siege met 806k: its idle Patrol stack (11 armies, 404 away) was cut to x0.6 by the
  base-kill split in `forecast.py` and `siege._owner_armies` and walked to the ring in ~25 s. BK_SPLIT (the leader is in
  one place only) now applies only beyond BK_SPLIT_R 540 (= OWNER_REACH_R, half a 180 s Annex walk). `siege-engage`
  cancels an owned non-main-base village in Regroup (row `sengcut`) once the whole force is there and M < SIEGE_KEEP_BAR
  0.75 x H, the bar `sinc` cancels at on arrival (44 s later in this match). Check: `sfc` `ta` of a leader's village
  counts an idle stack within 540 in full; `sengcut` before any `sinc` of that order, none at M/H >= 0.75 or at a main
  base, sietch or neutral village. Unverified: an unseen stack is placed at its base by the forecast.
  Built (192) (18d019a, unrun; follows (181)): `defense-keep` (`rules/defkeep.py`, wraps the Defense termination
  closure's stop calls): the engine does not end a Defense of our main base Success while `bkstate.own_base_siege` holds
  (a ring fight with no siege flag: Fremen's Tabr 153731 went 97 -> 92% while its Defenses ended within ~1 s). Row
  `dkeep2`, smoke `test_defkeep_runs.py`. Check (live only): `dkeep2` while a base loses life, the kept Defense still
  fights once its attacker group has left, a normal Success after the attackers are gone.
  Built (191) (1b9cb88 + 6881759, unrun): the Annex top-3 swap to a cheaper village happens only when its Hegemony per
  Authority beats waiting for the best: v2 x (c2 + m) >= v1 x c2 (v `_village_value`, c2 the cheaper pick's annex cost,
  m the Authority the best still misses; `annex/swapgate.py swap_waits`, split from valuation.py), else it waits for the
  best while Authority income is positive. 153731 Smugglers swapped off Hay-ur, 144005 Harkonnen off Pelesek. The
  workshop's FuelCell delay (Atreides g1890-2521 behind vanilla's Plascrete reservation) went to (184)'s follow-up.
  Check: swap rows only where the swap's value per Authority wins; special-region picks annexed when the Authority
  arrives.
  Built (190) (ad927a3, unrun; corrects (155)): trade and truce read racers by state: `_leader_gate` gives a faction at
  Hegemony >= LATE_HEG x LATE_KEEP 18000 that is ahead of us no Spice or Influence (row `dlead`), and `peace.py` refuses
  a racer's truce (why `racer`) unless we are besieged. Manpower is not tradable (its InitiallyTradable flag is unset):
  (155)'s Manpower give and `TR_MP_*` are gone. 153731: all six Influence sales to the winner Atreides (g4380 at 20082
  Hegemony to g5600 at 25626, Fremen's g5580 one included) fall under the line; the racers stood above 20k from g4360
  and an ETA test would miss the jumps (Fremen `fin` 68 -> 4), so the fixed line stays. Check: `dlead` `dn` 1 on
  Influence / Spice deals toward a faction at 18k+ ahead of the seller and no `dsend` after; `peace` refuse why `racer`
  on a leader's truce. The response-check hole: (201).
  Built (189) (a49312d, unrun): a hunt contest never counts or takes a running capture's members
  (`armyclaims._capture_record`, map `bccap`), only rally walkers. 153731 g5640: Atreides' Eyno capture held 12 of 15
  armies, then lost them; the 42 prio-10 `capconflict` rows were Patrol with capyield (harmless). The muster's Resupply
  rule is kept (956dc4a): Atreides' 77 Resupply orders ran a median 3 s, the persistent busy armies were our hunts, and
  a life-only `_takeable` would bring back 956dc4a's walk-off. The `footx` why 1 hand-over that let the Eyno claims
  lapse is with the village-strike agent. Check: no hunt `claimx` on a `bccap` member; `footcap` jc holds while the
  capture runs.
  Built (188) (082d348 + 4306599, unrun): the go moves its due (`kdue`) before the first dispatch when the stack is
  already due, so near armies no longer leave on a stale due; march trade: a stack that still holds at least the visible
  enemy's power in the fight (`Sin`, members within MARCH_JOIN_R) is no bad trade; a bad one retreats the whole stack
  together (deliberate 0 plus the faction's `rlatch` for every warzone the march judges, `heal/marchtrade.py`;
  `_rt_march` moved to `heal/marchhold.py`). 153731: Fremen's Arrakeen go lost 4 armies to a strung column (the stale
  due) and a `kfbad` abort on ready-only power, then the released armies fled one cluster at a time (`retreat` `adj`
  49-53 against 323-574k). Measured: marchers walk 5.5-5.9 u/s against the plan's 6 (no model change); the Resupply-held
  Elite left 9 s past `kdue`, inside the existing `late` rule. Check: the go's dispatch rows share one due; no `kfbad`
  while `Sin` >= E; after `kfbad keep 0`, `retreat disengage` for every cluster in one tick.
  Built (187) (a840ef3, unrun; overturns ac46f57's unconditional request): research asks for the Crafts Workshop unlock
  only while a special-region village is owned or a plan slot (`vhc1..3` / `vhw1..3`) at VH_SPECIAL lands within
  RR_PASSIVE_SOON 30 days. 153731: Harkonnen spent 600 s on the unlock chain with no special village. Check: no passive
  request for a faction with neither.
  Built (186) (3f037f0, unrun): two racers: a trailing AI at level >= 1 also fights the second racer (map `vtg2`,
  `armyclaims._bk_target2`): bkill proposes war (`PK_BKWAR`), no truce, pairs stance ST_LEADER, raidlaunch makes its
  villages Liberate-or-nothing and ranks them nearer; the base campaign stays on `vtgt`. 153731: the trailers targeted
  only the ETA leader Fremen and kept treaties with Atreides to g6500. Check: `vtg2` posted while two factions race; war
  proposals and raids on the second racer's villages; the base target unchanged.
  Built (185) (ff05f52, unrun): the 15-day ops sweep keeps every loadout op priced from OPS_KEEP_INTEL 200 Intel
  (`OPS_KEPT`); it refunded a held Cease Fire at half price. 153731's other drops were the Cease Fire reserve and the
  loadout filter, both right. Follow-up: assassination of a racer, (199). Check: no refund of a held op >= 200 Intel;
  Cease Fire cast when its gate opens.
  Built (184) (3c24886, unrun; refines 112940's carry design): Solari held for a waiting main-base pick
  (`reserve.held(fac, 'Solari')`) is no carry. 153731: net Solari ~0 for all, Harkonnen built no Command Post.
  Follow-up: (196). Check: carry net of the held Solari; a Command Post built at the CP cap.
  Built (183) (5b67a3e, unrun; reading of (176) in 153731): `vs_held` / `vs_released` behaved as designed: Harkonnen's
  `footcap` jc 740,220 was Atreides' power really standing at Eyno (`footsg` ni 7-12), jc 0 at g5680 followed army theft
  (`claimx held 65 ask 10 src patrol` x9 g5640, `ownrel mission Eyno why order prio 10` g5670; the capture agent has
  it), Harkonnen's lone 0.54x siege annexed Eyno (`footann` Success g5715), and the `raid skip why foot` rows were
  neutral villages. New row `bcamp` act `vswait` (K ours gathered, gc partners' gathered, need, wd): g5930-5990 both
  members stood 8-10 armies at Eyno with P 1.03-1.06M over a 0.97M bar and no `footgo` for 60+ s, and no row named which
  gathered term fell short. Check (live only): `vswait` where P passes with no `footgo`; fix the short term from it.
  Built (182) (0a002bf, unrun; refines (157), (161), (169)): a launched siege engages at the bar it launched at.
  `siege-engage` (rules/join.py) judged every owned village at ENTER 1.5 (x PART_X 2.0 while members were missing) while
  the launch gate 1d judges SIEGE_FC_ENTER 1.2, or SIEGE_FC_FINISH 0.75 for the finishing Annex (`sfc` `bar : 0` is 0.75
  truncated). 153731: Fremen's finishing Annex of Gur-nun passed at fc 84, `sengref` read M 150-431k against need
  1.2-1.55M for 85 s, `sinc` fc 46 cancelled after Atreides' H grew 515k -> 806k. Now an owned non-main-base village
  engages at `emit_fc_bar` (the gate's call); PART_X, neutral, sietch and main-base bars unchanged. Follow-up: (193).
  Check: `sengref` `need` / H = 1.2 (0.75 finishing), x2 when `part` > 0; `sengage` follows the last member reaching
  ENGAGE_R when M/H meets it.
  Built (181) (00e495d, unrun; refines (171)): `clear_idle_alarm` also treats a main base as under attack when
  `bkstate.own_base_siege` says so (in a fight below full life, or an at-war force at its door that its side does not
  hold), not only on the siege flags. 153731: Fremen's Tabr went 97 -> 92% under Atreides' strike with no `isUnderSiege`
  / besieger / occupier and `dquiet` n 19 emptied the Defense; the 5 prio-10 Defenses that ended within ~1 s were the
  engine's own Success / Cancel on siege-flag flicker (it ends any Defense without a siege flag within 0.5 s), not a
  loop. Follow-up: the lasting Defense is (192). Check: no `dquiet` while the base loses life; `sgnear` / `sgfc` rows
  with the kept Defenses; `dquiet` still for a quiet base with rebels near.
  Built (180) (7662e59 + 031182d, unrun): the leader ballot (`rules/councillead.py` `emit_lead_ballot`, called from
  `cv_trim` after the surplus cut and the first lost drop, `councilprop.emit_lost_then_lead`; 153731: all 12 `lead` rows
  had want 0, `getFactionVotesLeft` being ~0 before the cut): a trailing faction with no council objective backs the
  racers (`bkl`, the rival `bkrv`) on the Malus faction votes ArchitecturalSurveys / VehicleRegulation / SaleIncentive /
  ControlledMarkets (a faction vote's trait falls on its winner) and itself against them on the Bonus ones
  (ImperialPropaganda, InfrastructureValidations, TaxNegociations, CHOAMNegotiations, TroopInventories, MilitaryService,
  SpacingGuildRessources for a damaged base); the cheapest sufficient ballot, paid from Influence above the idle line,
  no worth cap; row `cnact` act `lead` (`tg` `gr` `lv` `fl`). `orv` already projects each rival's refill to the council
  (153731 `ic` 257 against a real +280), so the `rival` refusals g2405-g5411 stand; the realized No falls far short of
  the banks (153731 c9: 19 against 685 estimated) because later voters drop a lost No and the commit order rotates per
  council (eea9663). The commit order is not readable (050524c, REVERSING): each AI faction has its own ballot timer,
  the rotation is a real-time frame effect, so the No bloc stays the conservative upper read. Refined by (211). Open
  (live): 153731 c9 Harkonnen's 0 on the Eye's No. Data: no vote touches the Spice tax and none cuts Hegemony directly
  (GENERAL); vanilla's faction ballots do not aim (144005: Malus votes fell on Smugglers / Fremen, never Atreides). The
  144005 Speaker losses (550 vs 540 c9, 510 vs 501 c11) were No-bloc arithmetic, covered by (167). Check: trailers'
  `cnact` `lead` with `want` > 0 and `res` 1; `cnr` `wk` = the leader on a Malus vote; no `lead` row for the leader or a
  faction with a `cnobj` objective.
  Built (179) (4a8615e, unrun; overturns the time term of 5d660f4 / (160)): `_passive_worth` = PASSIVE_HEG_PRICE 12 x 8
  x (1 + h / 30000), for the pick and the swap. 144005 Harkonnen's only special village Pelesek (annexed g4906,
  Authority-bound) got a Dew Collector and an Airfield, the workshop `new` -16..-21, `bres` r157 g6965, `vheg` `p` 0 to
  21.1k; (160)'s share-left factor read 27-36 at 19-21k against ~57 upkeep. Pelesek's late annex was Authority income
  (~10 a day, cheaper villages first) and a base-defence fight taking its army, and the Missile Batteries were carried
  fillers (`esteer` why upkeep -25): no rule changed there. Check: `esteer` passive `new` >= 90 at h 15-21k; workshop
  `bdone` soon after the capture or a `cdem` swap; `vheg` `p` > 0.
  Built (178) (1624975 + 5b5007c, revised 46be164, unrun; extends (156), (151)): the press split: while `bcpc` is
  posted, the villages' share R of the pooled reachable power `Pm` is the need (their side x `BK_PRESS`) of the held
  press target, else of the cheapest leader village an army of the member reaches (map `spn`, priced in the scan even
  with no free army), else 0; the base claims `BC_PRESS_SPARE_K` 1.0 x min(go bar, `Pm` - R) x `pmo/pm`. At `Pm` >= bar
  + R the go departs as before; with no reachable leader village the base keeps the whole pool. 144005: `Pm` 1.25M vs
  1.5 x bar 1.26M left no spare army, Fremen's Lardah Annex dropped `weak` (the `hold` jump 165k -> 534k was partner
  credit leaving with the partners' muster); 153731 g4450-4880: the (`Pm`/bar)^3 fade still gave the base nearly the
  whole pool (`bkpress` `ah` = `ar`, `bq` 0). Check: `bcamp press` `rv` = the cheapest reachable leader village's need
  with `tn` 1; Annex / Liberate orders on the leader's villages in phase 1; `bcgo` at `Pm` >= bar + R.
  Built (177) (f31a6d8 + 487777e, unrun; refines ebc1b8c, 638d791): `main-rank` scores NaN a Main_* kind no district
  takes (all NotEnoughSpace) or whose benefit is unusable now (Manpower / TrainingSlot givers without free Command
  Points, `_cp_thr`; Influence capacity / charter / vote kinds below CN_SURPLUS_KEEP of the cap and with no live charter
  / Governor plan: `cnres` > 0 or map `cnpl` posted by `emit_surplus_invest` within CN_BEAT; LandsraadQuarters halves
  each charter click, `getInvestmentCost` attribute 834); row `mdead`. Ruled out: main-base dismantle-and-replace (no
  refund found, full price again). Check: Atreides `bres` r 77 on Main_* = 0 (144005: 14); `mdead` why use for
  RecruitCenter / MilitaryAcademy while `cpf` < 4; LandsraadQuarters / CouncilChamber `bstart` only near the Influence
  cap, with a `rsv` row or `cnact` `surp` within 300 s.
  Built (176) (016d94f + 0d83073, unrun; narrows the (140) reading of 951fde3): the village strike's partner credit
  after the launch is the power at V or within VS_ARR_T 45 s of it (`vs_held`), not the claimed power; the raid's `foot`
  hold on V ends (`vs_released`) when no `footgo` came within BC_FF_GO_T + `bcvsd` of V's pick. 144005: lone sieges at
  0.33x (Smugglers Mimha) on credit from armies at home; `raid skip why foot` x8 with no launch. The capture's `ff_alt`
  fallback for V is Annex, else Liberate, never Pillage (a Devastated village keeps the leader's workshop passive;
  overturns cc8f8b5 for V only). Check: `footcap` `jc` after a `footgo` = members' power at V; `raid skip why foot`
  stops ~180 s + `bcvsd` after a `vstrike` with no `footgo`; `footalt` rows on V show a Liberate, none a Pillage.
  Built (175) (d237f7a, unrun; refines 2f76ae6): the go's melt peak and test read max(ring, members' near-base power
  `gsup`, map `bcgps`); `kstrike` carries `near` and `pk`. Check: `kstrike why melt` only with `near` < 0.9 x `pk`.
  Built (174) (037b300, unrun): `build_spice_first` affordability counts reservations above REFINERY_PRIO 4 (vanilla's
  Refinery reservation, 400 Plascrete per discovered spice field, released only when built); the turret path stays at 3.
  144005: Harkonnen's Refinery reservations froze ~1200 Plascrete ~3900 s, the full spice villages got no `sdem`. Check:
  `sdem` at full spice villages; Plascrete not idle above 1000 with a Refinery pending.
  Built (173) (0632c05, unrun): CHOAM techs follow the stake plan: `chstake.plan_stamp` (map `chplan`, TTL CH_PLAN_TTL
  300) from the share buy; research.py's 6th owner `choam` (`_choam_cut` / `_choam_request`, RR_P_CHOAM 30), row
  `rchoam`. 144005: CHOAM techs researched with no stake. Check: `rchoam` plan 1 before a CHOAM tech `rdev`; none
  without a stake plan; the stamp does not flap.
  Built (172) (f16bef1 + d93ecee, unrun): the ops buy (`getAllPossibleMissions` wrapper, opsbrain/buying.py) drops
  candidates whose `getMissionCost` exceeds the Intel or Solari stock (`opbuy` `drop`); vanilla `checkMissions` buys
  nothing while the dearest candidate is out of reach. 144005: 1-3 operations per faction with Intel idle. While
  Atreides holds its Cease Fire Intel reserve (ff3cc3d; ~0 Intel income, 185 flat g1100-4100 in 144005) it posts the gap
  to CF_INTEL in the kit maps (KIT_NEED / KIT_KEEP), so the goods pass asks a partner for Intel against Solari.
  MGearSabotage's hold stays (no slot or Intel taken from a better op; d8ef695). Check: `opbuy` `drop` rows, more
  `opcast` per faction, Intel not banked past the cheapest mission; Atreides `tneed` res Intel own kit then `tdec` /
  `tquote`; Cease Fire bought before g4000 and cast earlier than g7050; `opcast` why `turrets` in a siege-heavy match.
  Built (171) (6c03660, unrun; narrows (165)): the main-base Defense pick is emptied while no active main base is under
  a real attack (`heal/homespare.clear_idle_alarm`, row `dquiet` f n). Cause (decompile; `140258`, `144005`): the engine
  ends a Defense Success when `!isUnderSiege && besiegers <= 0 && occupier == null`, the negation of vanilla's
  `isUnderAttack`; our `base-alarm` forced that true with rebels within 80 of the base, so a prio-10 Defense of every
  idle army ended in Waiting within 0.5 s while `addOrder` stripped the armies from every lower order (Harkonnen
  Resupply at Tuoin cancelled `ph 1` 77 times; 18 armies off the Aynha capture at 112:40). An empty pick makes no order;
  the base stays in `undefendedStructures` (recruiting). A real siege, besieger or occupier keeps the all-in Defense and
  `home_spare`. Check: no prio-10 Defense `end` Success `ph 1` within 1 s of its `order`; `dquiet` rows; no Resupply
  `Cancel ph 1 src removeUnit` runs; a real base siege keeps its Defense.
  Built (170) (b519e7e, unrun): the `bstall` streak (`tstall` branch of `econ.build_bres`) restarts when the pair's last
  refusal (map `bstl`) is more than BSTALL_GAP 90 s (3 pick passes) back, as the full-village branch already did with
  FULL_BAN. 144005 had non-full `bstall` rows with `for` 418-4057 (Harkonnen Talron PlascreteFactory 3965,
  MonitoringStation 4057) from a first refusal far in the past, banning the kind for BSTALL_BAN. Check: no non-full
  `bstall` with `for` above BSTALL_T / BSTALL_RES_T plus one pass (~150 s, ~330 s for r 16); real stalls (Main_Command r
  16 `for` 300) still fire.
  Built (169) (3b7ff4f + ccc6793 + 0814ad0, unrun; refines (157)): `aimod_field` is the engine's own idle list for the
  siege kind (`getUnits` with `HAI.getDefaultUnitQueryArgs(kind)`: an army in an order of priority >= the kind's
  `aiPrio` is busy, a lower one such as Resupply 0 is free), less the pick wrapper's removals (life under PICK_LIFE, a
  claim above SIEGE_P, harvesters), then ETA <= T and `aimod_vsupd`. Vanilla `pickUnits` has no radius (JOIN_R is only
  our top-up's). The 270k at g4979 was Harkonnen's armies within 900 of Hay-ur, which `dthreat` drops beyond LOCAL. The
  launch fields what the gate judged: the gate stores its pool and bar for an owned village it passed (maps `sfp` /
  `sfb`), and the siege-join's step 2b adds the nearest pool armies at any distance until our side reaches bar x theirs
  / terrain, else the pick is empty (`sweak`), comparing our power x terrain + the joint press with bar x their side as
  the gate does (1f22f3d); the pool leaves fighting armies out (killplan 061533). JOIN_R and the near top-up stand for
  neutrals and sietches. Check: `sfc` `fl` / `thp` / `n`; `thp - (ta - fl)` ~ 270k at a Hay-ur-like spot; `join` `M` ~
  `sfc` `ours` at the same launch; no order at M/H below the bar.
  Built (168) (a7d2475, unrun; overturns 619883f, 057b243, d6978e9, 2bce28e / c92b592 and 83578ce's Guerrilla Tactics
  ask: the water chases of Built (127), (129), (139), (122)): reach is not a water target (user: "100 is ridiculous
  number, people in real games are fine at 25 water, even far off the map"; `140258` Smugglers `watn` 44 -> 101 while
  Atreides won at 18-56). Engine: max supply ~50 + 5 x water (25 water = 175); drain 50 a day only off allied ground; 0
  supply kills in about a day; the vanilla siege gate's path cost under 0.7 x supply gives one hop of ~230 at 175, so
  the limit is hops, not water. Removed: the research reach owner and water keys, `reach-water`, the Recycling Vats rank
  and hold exemption, the UHQ reach score, `reachwater.py` and its maps, the Annex scan's per-pass pricing, the foothold
  pick's lack reading, the denial wait's reach time. Kept: `uhqgate`'s stock condition, `sdrop-trip`, the
  engine-mirroring reach checks (GENERAL Supply; AI-POLICY "Reach is not a water target"). Check: no `rwater` row, no
  `rsteer` `req` 32; Smugglers water settles ~25-45; a stack with no village in one hop (`footx` why 4 `nc` 0) takes a
  stepping stone or a drop trip within ~300 s, not idles.
  Built (167) (beb61c0, unrun; refines Built (152) de8827a): charter No bloc and order. `councilinv.py`: the
  sole-candidate No bloc is CN_NO_SHARE 0.78 of the ineligible AIs' ballot votes (`placeVotes` places the whole bank by
  coefficient; REVERSING "Size of the No bloc"), replacing the /3 that fitted final tallies after our own `lost` drop.
  The Speaker is bought first (only its reroll guards a holder against LossOfRights, Built (149)); an extra charter
  (Eye, WaterSellerUnion) while we hold one needs the Speaker held, since two active charters let LossOfRights be listed
  and it revokes all (row `nosurp` why `expo`). Check: `surp r CouncilSpeaker` first; `nosurp expo` with a non-Speaker
  charter held; `rival` `orv` ~0.78 x the ineligible banks.
  Built (166) (merge 34c7e63, unrun; extends (158), spos ownership): siege armies waiting in the ring. Hay-ur `140258`:
  Smugglers' staged S_Demos (order in Regroup, `ph 3`, 76-116 from the village) were pulled out of the ring by vanilla
  micro (`Idle -> Attack(MissileBattery)`; `odead` 44239 g6915 by the battery), not by an early Engage (`sengref`
  refused every time). `stage` stamps every army of an order in Regroup on a foreign structure (`spt` / `spg`), and
  `micro.spos_owned` holds micro's attack on a turret, or on an army farther than SPOS_FIGHT_R 60, for 20 s after the
  stamp. The `join` launch on a leader village waits on `aimod_jsync` and records `joint_launch` like raid's `jcr` (step
  6, row `jwait`). Check: no `micro Attack(Building)` for staged armies before `sengage`; no turret `odead` with `ph 3`;
  `jwait` then the launch.
  Built (165) (2bfa90c + e417759, unrun; extends (161)): home Defense spares marching sieges. `heal/homespare.py`
  `home_spare`, shared by the main-base Defense pick (prio >= 10) and the village (`checkStructures`, prio 5) pick: our
  Military sieges before Action stay on the attack when no faction besieges or occupies the site, the home armies left
  have >= ENTER x the raiders' `aimod_threat` power within LOCAL (rebels aimed at us count there, not in the forecast)
  and pass DEF_GATE over DEF_FC_T. Row `dspare` (f n fc% s); `dkeep` unchanged. Cause (`140258` Harkonnen): `base-alarm`
  plus oppression rebels near Carthag made a prio-10 all-in Defense about every 0.5 s (`order` prio 10 n 19-20, `end`
  Success in Waiting); the steal scan took one army per round from the marching Annex until take-keep cancelled it.
  Check: `dspare` before Defense `order` rows at rebel sites; no Annex `stop src AIOrder.removeUnit` from them; none
  with a faction at the site or home under 1.5x the rebels; a Tuoin-type Annex reaches Action; Authority leaves 500.
  Built (164) (4f2ff7e, unrun): a rival's running Peaceful Annexation is public (user: "i can see peaceful annexes as a
  homan of other faction"), and the Annex choice reads it on its top candidate (`annex/rivalpa.py`, from
  `_annex_value`). It races (the pick stands, no `aswap` walk-away) when Authority eta + 1.5 days of occupation fits the
  time left and `aimod_field` has a free army within the rest; otherwise the village drops below the 2nd candidate and
  no army is sent. `140258` Hay-ur (Atreides start g4767, our land ~g4937 vs g4918) reads `w 0`. Pillage denial stays
  with `capcontest` / raid's race skip. Row `arace`. Check: `arace` rows on a village with an Atreides `pstart`; `w 1`
  ends in our Annex landing before `pstart` + 150 s (the rival's refund); `w 0` in a pick change.
  Built (163) (b2c60db, unrun; extends Built (137)): the public Authority ledger (`vheg` `sk`) charges Underworld HQ
  installs. `140258` Smugglers spent 1730 Authority: ~960 in 9 Annexes (seen), ~700 in 15 HQ installs (not seen), so
  `sk` sat at 500 against `econ au` 6-250 (median over-read +256). Pillage costs 0 Authority (data).
  `hegfinish._charge_uhq` counts the villages hosting the faction's HQ (`hasUWHeadquarters`, public) each pass; a rise
  debits the engine's `getCost(InstallUWHeadquarter)` per HQ. Check: Smugglers `sk` within ~60 of `econ au`, dropping at
  each `uhqtry rs Success`; other factions unchanged. Fremen's "unexplained" drops (g1498 62, g2571 116, g4875 266) are
  Annexes the ledger already charged (`sk` fell with them); Annex refunds (5 jumps, 4 factions) and sietch pillage (40,
  none in the match) are left unmodelled as too small to matter.
  Built (162) (9ab25dc, unrun; overturns 5dd8a06's "Spice cannot be bought with Solari", which predates the black
  market): Fremen missed 3 of 10 taxes in `140258`. g1930: quest `RM_FindValuables` (300 Spice -> 2000 Solari) completes
  through `AIQuests.tryResolveSubquest` (group 3, no timer), which the quest hold did not wrap; `questhold.py` wraps
  both callers. g6752 / g7502: production 26 a day x 25 days = 644 against cost 656; `build_spice_hold` called it out of
  reach (`cov` 594 < need 653), vanilla's ratio 0 sold the flow and the black market saw a gap of 653 and bought
  nothing. Reach now adds up to SPX_BUYS 2 black-market purchases the Solari stock pays (`spxhold` / `spxout` gain
  `bm`). Check: `spxhold` `want%` 100 with `bm` > 0, `spn` ~ `spp`, `bmkt buy` in the window, `taxat ok 1`; `qhold price
  300` where a 300 `spstep` lump was.
  Built (161) (c244bcd, unrun; extends 7758832 and 94d436a): neutral sieges judged at the keep's bar. Harkonnen's 7
  Annexes of Tuoin at Authority 500 ended `sinc` fc 43-61 (2) or Defense takes (5); Smugglers' Tuoin `sinc` fc 65.
  `join.py` step 4 empties a neutral-village pick below SIEGE_KEEP_BAR x its side (`sweak`); `annex/powerdrop.py` drops
  a neutral candidate below the same bar while another stays (Tab-Al'nit, Sablat, O-waz etc. were never tried);
  `orders.py` steal-cancel keeps a siege of >= 4 armies sharing <= 1/4 with a completing Defense. Smugglers' one Annex
  per ~700 g is Authority income (au < cmin in ~85% of samples), not a loop. PeacefullyAnnex is Atreides-only; `afveto`
  is the Airfield veto. Launch bar: (207). Check: no `sinc` Cancel on a neutral Annex sized at `join` M/H >= the launch
  bar; `apower` rows with a neutral `tgt`; `ocan` n >= 4 sh <= n/4 and no Cancel.
  Built (160) (5d660f4, unrun; reverses ad383e7's ordering): Crafts Workshop (8 Hegemony a day, special villages) priced
  as passive Hegemony: `_passive_worth` = PASSIVE_HEG_PRICE 10 x 8 x (30000 - h) / 30000 for the pick and the swap
  (replaces CRAFTS_BONUS 40); RR_P_PASSIVE 44 over the cap owners 42 / 41. `140258` Atreides unlocked g2945, built
  g4218-6026; HighCommand ran first. `bstall` r8 is a Sandstorm. PASSIVE_HEG_PRICE 12 (f060877): Fremen g2720-4765 `reserve` held 500 Plascrete for Main_* picks (score 45, `rv` 0,
  not (148)'s case) over a workshop at 14-37 after upkeep; Smugglers' only special village Eygah got a Missile Battery,
  Recruitment Office and Dew Collector, the workshop at `new` 3 to -7. Check: workshop `bdone` within ~300 game s of the
  unlock `rdev done`; `esteer` passive `new` >= 50 early; no `rwait` Main_* with stock > 150 while a workshop `bpick`
  waits; Harkonnen builds at a special village.
  Built (159) (2709cbb, doc): `getInterestLevel` LossOfRights: Yes is interest 3 for every AI whenever any non-ally
  holds a charter; a holder's No is capped by its own bank (500 / 750 against a Yes reach of 1015 / 1047); passed 16 of
  18 appearances in 72 logs; no ballot defends charters. Defences: the Speaker reroll (149), fewer than 2 active
  charters, re-winning a charter in the same council. The `140258` c11 Speaker `lost` drop was correct (696 against a
  placed No of 726); (145) stands.
  Built (158) (5af93c9, unrun): village strike, one besieger per village (vanilla `tcan w 7`). Backers of a partner's
  siege of V fight its defenders with a direct ArmySiege within BC_DR_AT (`vs_back`), no order; V keeps its clock while
  a partner or we besiege it. Fremen's w 7 at g6890 was S_Demo 74218 attacking the MissileBattery, not Smugglers' order.
  Test trimmed (a doAction count pinned the choice). Check: `vs_back` rows, backers in the fight, no `tcan w 7` on our
  launches.
  Built (157) (3b7ff4f, unrun): the siege launch gate judges the fight that would happen (Hay-ur: Harkonnen armies 3742
  / 51205 stood ~516 away at g4979, the analysis was wrong). At a structure another faction owns the forecast reads
  `aimod_dthreat` (a third party at war with the owner counts only within LOCAL); the gate's `units` is `aimod_field`
  (`rules/fieldable.py`), read by the Annex power drop and capmode too; `emit_besieged` refuses a village another
  faction besieges (`space why besieged`). `sfc` adds `ta fl tc tm pj thp n`. Check: `sfc` n x avg power ~ ours; `join`
  M not far below `sfc` ours; no `tcan w 7` on our launches.
  Built (156) (51e5599, unrun; extends (151)): press muster release. `bkcamp/phase.py` sets the phase-1 spare share to 0
  while `bcpc` and `bckf` are posted and the muster cannot reach the go bar at its mean gain before the strike would
  land (`140258` musters reached it in 65-100 s against ~240 s, so they were kept). `kl` is not re-priced: overdue
  counts in `lnd`. Check: phase-1 holds end when the press is posted and the muster is slow.
  Built (155) (69c6c20, unrun; refines 339f553; its Manpower give dropped by (190)): idle stock buys what is short.
  `140258` / `125938`: Atreides at the Manpower cap from g4620 and on 3.5k-16.4k Solari while Plascrete was 58-145;
  goods gives were only Solari, Plascrete, Intel, Influence. `tradegoods._pick_give`: a Plascrete / Intel need asks 450
  / 150 with Solari >= 6000. `chstake.hoard_target`: a kind outside `CH_STAKE` takes the 10% line only while the path
  costs <= 0.75 of its idle Solari ("not all AIs buy": only a hoarder). No early CHOAM start: the early window is
  Solari-bound (Harkonnen free 576 at g900 against a ~4k run), the pool sat ~20% open, no win. Check: `tdec need amt
  450` on 6k+ Solari, `chbuy m stake tgt 10` outside `CH_STAKE` only with `free` well above the path; no `chbuy path`
  loop on small stocks.
  Built (154) (032d7c4, unrun; refines c194cfb, LEAD_RATIO / LEAD_HEG kept for one late faction): two racers. With the
  second also past 20k the position top is the leader at any lead (`RACE_LEAD`, `LATE_KEEP` hysteresis), the other is
  its rival (`bkrv`, `bkill act rival` / `rival_off`), and `victory.py` makes the rival the target of the leader's own
  response (accelerate, kill or disrupt); third factions keep the one leader. `125938` / `140258`: 58 game days of
  20k-30k with `vplan` none. TESTBED `closerace` now expects racers. Check: `bkill act leader` within ~90 s of the second
  crossing 20k, then `rival`; both racers' `vplan` lvl >= 1 or accelerate; `pdec` war between the racers; no
  `rival` / `rival_off` pair closer than ~120 s. The leader's `vplan` `lead` names its rival.
  Built (153) (769fa06, unrun; overturns b9126b3's enemy-village annex hold and the unconditional `choices` hold):
  `140258` Smugglers logged 283 `raid skip why annex` against 8 pillage starts; the `aa` block skipped every village while
  any Annex was affordable (cmin 123-149 against au 100-200). A Pillage costs no Authority and gives about 1k Solari, 0
  Hegemony; it takes that village's own Annex (Devastated 20 d, our cost +100% for 90 d). `aa` is gone; `dn` holds a village,
  enemy too (not the leader's), only while `annex_now` says we can pay it now and an army reaches it; a `choices` pick
  is held only when enemy and `annex_now`, or neutral and `pillage_dear`. Check: `skip annex` only with au + 45 s of
  production >= cost; Smugglers pillage enemy Hay-ur and unaffordable neutrals; Annex success not lower.
  Built (152) (de8827a, unrun; overturns the "no No bloc" of 26502f2 / 479224c, not bb600b8's whole field): charter clicks
  (`councilinv.py`). A sole candidate's No bloc is a third (`CN_AGENDA_SLOTS` 3) of the ineligible AIs' ballot votes
  (No 0 / 166 / 42 / 103 / 6 against ceilings 726 / 289 / 326 / 315), a price check, not a block; the rival test charges
  the clicks to the target plus its lead; a chosen CouncilJudge no longer makes the slot "useful as it is"; rivals and
  we are judged at the ballot (`emit_ballot_votes`: usable + income to the council, capped by room under the cap). Check:
  `cnact` `surp`, `nosurp` why rival with `orv` near a third of the ineligible banks, then `cnr`; a chosen Judge leaves
  `surp` clicks for another charter.
  Built (151) (b841752, unrun): press release. `victory.py` posts `bcpc` on `mode press`; `bkstate.press_late` frees a
  campaign army off the ring once `GO_DUE` + `BC_PRESS_LATE` 30 s passed with no strike (`pressready._launch_ready`, the
  `strat` `camp` drop, `_takeable`). `140258` g6850-7255: three members held a go that never struck (`nogo` low, `dep`
  -14..-230 s, `kr` 96-107 against `elr` 22 -> 10). Check: after `bcamp nogo` `dep` < -30, `strat` launches on leader
  villages and `bkpress` `ah` < `ar`, no `strat drop why camp` for those armies; a campaign that strikes is unchanged.
  Built (150) (ce9ada4, unrun; refines Built (136) 02ba896 + 24d30c1): `140258` Smugglers were below 0 Solari in 34 of
  1012 snaps (g810-1620 to -154; g3120-3600 to -179): `solari_carry`'s 10-day mean read +17..+41 (g484-1135) while the
  instant net fell +20 -> -20, and +8 against -100..-32 at g3255, so `sol-recruit`, `uhq-gate` and the Traffic Station
  spends passed and `sol-balance` shed late. `net` is now the lower of the 10-day mean (`solema`) and a 3-day mean
  (`solemf`); `credit_net` adds a shed army's upkeep to both. Check: `solgate` / `soldis` `net` near the same g's `soln`;
  Smugglers stay at or above 0; Harkonnen does not over-shed on its swings.
  Built (149) (d318af6, unrun; refines Built (145) 8f854df): decompiled, `125938` C10 LossOfRights stayed on the agenda
  through a vanilla gap: `Politics.checkSpeaker` rerolls it only when the Speaker holds the Governor charter, so
  Atreides (Speaker + four charters, no Governor) kept it. `rules/councilspk.py` wraps `checkSpeaker`: an AI of ours
  with a reroll left that holds a charter rerolls the LossOfRights proposal through
  `LandsraadManager.rerollResolution(res, f, null)` before the original body runs; row `cnact reroll` (`r`, `n`
  charters, `res` EReason, 1 = Success). The 100-Influence cancel is a data capability no faction has (attributes
  `Allow_CancelResolution` / `Allow_CancelNegativeResolution` are granted by nothing), so there is no AI decision to
  make. LandsraadRepresentative is never available while the Political victory is on (`isCharterAvailable` hard-codes
  it), which explains `nosurp` `ne` 4; the `repr` probe is removed. Check: `cnact reroll res 1` at SpeakerReview of a
  council where the Speaker holds a charter and LossOfRights is on the agenda, then no LossOfRights `cnasm`.
  Built (148) (ebc1b8c, unrun; refines Built (142) 638d791 and 1be14e2): decompiled `checkAddUpgrade` ->
  `implInlineAddUpgrade`: the district argument is an input index (NotEnoughSpace past the data length or on a full
  district), so Built (142)'s any-district loop stands; Arrakeen's district 0 has one slot. `rv` 400-550 is vanilla's
  `BuildingManager.regularUpdate` reservation of a Refinery (`ERRStructureBuilding`, aiPrio 4, 400 Plascrete, no
  timer) for each discovered spice field, freed only when that Refinery goes up (125938: the contested O-waz one,
  g2358-6566, inferred from `tresv` / `bpick`), plus queued IsInCombat / IsOccupied picks. `getReservedResources(k,
  prio)` counts reservations strictly above the pick's aiPrio, and Main_* had none, so the Command Post needed stock
  900 while 150-Plascrete village picks went up at 550. Now data patch `props.aiPrio` 5 on all 27 Main_* rows
  (`patches/data.json`; `mod.py` `apply_data_patches` accepts `add` for a key vanilla lacks; applied by `testbed on`);
  `rwait` `q` / `rp` read the pick's own aiPrio (`reserve.ai_prio`); MAINB_CP_FREE removed: the Command Post lift
  holds while net CommandPoint is under the faction's cheapest army unit upkeep from data (`mainrank.cp_need`:
  Atreides 4, Vernius 2, the rest 3). Check: Atreides `rwait` Main_Command `sc` >= 58 with `rp` without the 400,
  `bstart` Main_Command near stock 500 well before g5160, `buyx` failures gone; Smugglers' Vats `bstart` well before
  g5123. Watch: a Main_* request queued while the main base is in combat reserves at 5 above Refineries.
  Built (147) (e3e882e + revert 2127187 of Built (141)'s trade pact; refines 7e54758 and e85357c): trade at war.
  Decompiled: `checkStartTrade` f@2450 has no war test; `checkTradeResource` f@23755 / `getDiplomaticReason` f@3434
  pass when the status is in the resource's `diplomaticStatuses` (Spice, Solari, Plascrete, Manpower, Influence,
  Agent, Intel list War and Peace; Water, Fuel Cell, Knowledge none); `tradeRequestReceived` f@8283 and
  `getResourceWeight` f@2478 carry a war term only for a human sender. So an AI-to-AI resource trade at war is accepted
  on its weights. `125938` Fremen's `nopartner` (g5980, tax missed by 44) was our own war skip. The tax tick, the goods
  pass and the Spice hold now skip an at-war faction only when a siege (`psh` / `pbs`) or a war decision (`war_intent`)
  holds the war (`trade.war_trade_skip`; the leader is still skipped, an Agreement treaty still needs a Truce). The
  trade pact (PK_TRADE) had no partner left only it could reach and is reverted. `aimod_tin` also refuses an incoming
  request that takes Solari / Plascrete below `held` (`rvc`; 125938 Atreides confirmed Plascrete requests through
  vanilla at g2500 / g2580). Check: `tcand` toward at-war factions, then `tsend`, `tsettle` and `tpay ok 1`; `tdec
  nopartner` `nw` only for a siege or campaign war; `tin act refuse why held` while a held pick stands.
  Built (146) (d40a44e, unrun; refines 77c4462 and 24e39f4, closes Built (135)'s capture-mode item): `125938` Atreides
  g6900-7504 was Authority-bound, not gate-bound: `au` 89 -> 313 at ~11 a day against a cheapest Annex of 302; no
  `nolaunch` / `sfc` / `apower` row; the 302 was payable at g7444 and the tax won at g7504 (h 29079 + 800 stays under
  30k before it). The ~212 price was the Peaceful Annex's, ownerless villages only; Gur-nun / Nunin had left `acand`
  (g3040 / g4840; `vheg` `pk` 0). Real gap: Authority 203-329 with Influence 550 unspent g5080-5450, because the PA
  is asked only from vanilla's candidate list (supply reach, not Devastated). Now `annex/pannexsweep.py` offers one
  ownerless village outside the candidate array per Annex pass to `emit_pannex_reach` (`_pannex_ok` noreach, the
  engine's `checkUseAbilityOn`); a refusal logs `pannex` `r` per village per 60 s. Capture mode V (`capmode.py`
  `_cap_power`) must pass the launch gate's bar (`siege.emit_fc_bar` / `emit_fc_ratio`: the kept V every pass except
  while a capture runs, a candidate only when it would be the pick); CAP_STALE_T stays for non-power failures. Check:
  `pannex` Success for an ownerless village outside `acand` within a pass of the Authority; refusals with the engine's
  reason once per 60 s; no 600 s `cmode` hold on one `tgt` with `footx` why 5 while another village passes.
  Built (145) (8f854df, unrun; rows only, no decision rule changed): `125938` C10 (g6004) Atreides' LossOfRights No
  ballot was unwinnable, not a misread: `cnasm` my 750 = its whole spendable, `lost` dropped best case 792 + 9 tie =
  801 under the open 845 (Harkonnen 390 and Smugglers 430 placed, 25 minor houses; `want` is the open tally, not the
  opponents' stock). Against a visible 792 the Yes side's `cut` keeps 845, so holding loses by 53 for 650 Influence;
  the later cuts to 0 / 100 answered the zero ballot (`cap` 42). d810fe1, fb66d0b, 38eac7e, 80cf4e1, 7dbb60a, fd592c3,
  bb600b8 stand. Data: LossOfRights has no target and no duration, so the 100-Influence cancel has nothing to remove.
  Rows: `cnf` `cap` (`councilpay.emit_inf_cap`, `getMaxResStock`); `cnact lost` `ld` / `sd` / `pnd`; new `cnact repr`
  (removed by Built (149)). Check: `lost` `ld` < `want` on every drop, or the drop passed `_answer` (councilsteer.py; 140258 Atr
  g1200, Har g3001); Influence under `cap` at `cnf`. Speaker reroll, cancel and the
  Representative: Built (149).
  Built (144) (46e7f3b, unrun; refines cc8f8b5 and Built (140) item (b)): `125938` Smugglers sieged Sadram alone
  g7015-7055 on `footcap` P 992k / 1.29M = own 626-660k + `jc` 366-628k, Fremen's free post `bcvsf`, while Fremen's
  pack was n 1 / 0 (5-7 of 14 armies claimed, the rest `stay` refill, retreat at K 143k). After the coalition's launch
  (`bcffgo` within BC_FF_GO_T) a partner's credit is the power its muster holds claimed for V (`bcvsc`, posted by
  `vs_held` after the claim loop: gathering, walking, besieging); before it the free post still forms the coalition.
  Check: `jc` after a `footgo` tracks the partner's claimed power and reads lower than before it; a retreating partner
  leaves `jc` near 0 within 20 s and no lone siege starts under the bar.
  Built (143) (1031677, unrun): Black market Spice for the tax (`rules/blackmarket.py` `aimod_bmarket`, chain after the
  trade tick, every 10 s). The `SmugglerBlackMarket` "Buy some Spice" (300 Solari -> 150 Spice, a type 0 priced action)
  is never taken by vanilla (empty `aiWeights`; `isWorldEventActionValid` needs Solari above its high goal). A faction
  with a fresh `tneed` buys one market per pass through `WorldEventComponent.startOrContinueAction(fac, 0, null)` (no
  army, no Discovery gate), only when the markets in reach (`canStartOrContinueAction`) close the whole gap and the
  Solari carry and stock pay the whole price. Row `bmkt`. Check: `bmkt act=buy rs=1`, then a smaller `tneed`, then
  `tpay ok 1`, Spice +150 and Solari -300 across the buy. Unverified: that the call pays and consumes the event.
  Built (142) (638d791, unrun; refines 1be14e2 and e85357c): `125938` Atreides ended on 20.4k Solari with `cpf` 0-2 and
  its Command Post at g5160. Main_Command / IntelAgency / Embassy read vanilla's score in `rwait` (sc 13 / 16 / -13;
  Harkonnen's Command Post 58): `main-rank`'s `_af_can` asked district 0 only (Arrakeen has 6), so a kind read not
  buildable once district 0 filled. `rv` 400-550 is vanilla's reservation for aiPrio 3-4 buildings (Refinery 400
  Plascrete and the 150s), counted against Main_* picks (no aiPrio); the Command Post waited for stock 900 while
  150-Plascrete village picks kept it under. Now any district counts; the Command Post +MAINB_RANK more while net
  CommandPoint < MAINB_CP_FREE 3 and its Solari is in stock (the Vats rank was removed by (168)); `rwait` adds `hk` (holder) and `rp` (vanilla reservations above priority 3). Check:
  Atreides `rwait` sc >= 58 for Main_Command, its `bstart` well before g5160. Incoming Plascrete requests: Built (147). Agent on: the district
  argument and vanilla's reservation: Built (148).
  Built (140) (951fde3, unrun; refines d72decc = Built (126) and de54789 = Built (128)): `125938` the village strike
  never landed. (a) `vs_yield` read the member's power post `bcvsf` (written only by a pass that tests V, fresh 20 s);
  Smugglers' g6855 pass ended `footx` why 1, so the press picked Aynha (g6870) and Tuoin (g6940) and dropped each `vs`
  10 s later. A membership stamp `bcvsm` / `bcvsmt` is now posted first in every strike pass and the yield reads it; a
  village the member's own spare power alone beats at BK_PRESS stands (pick, keep, raid's pressed village): Tuoin M
  715k against H 322k, hw 1, beat walking to V = Sadram (hw 0, H 627-800k, the partners never came). (b) Lone siege:
  Smugglers' 18 armies rode Fremen's 110 s old `bcffgo` (Fremen retreated at K 143k) and sieged Sadram alone
  g7015-7055; ForcePeace g7060.1 ended one faction's war for 100 Influence. Decision: packs arrive together within
  their walk difference (sync kept), no hold at V's ring, a strong pack goes alone; no new launch rule. (c) The `vs_l2`
  second run's `footx` shared the first run's throttle (`bcffxx`); it has its own (`bcffxv`) and a `v2` field. Check:
  no `drop why vs` 10 s after a pick; `footx` `v2` 1 rows with V's why / nc / pb / pn / nl; two members' `footsg` n>0
  within ~30 s. Partner credit after the launch: Built (144).
  Built (138) (8ada5da + 787d7e0, diagnostic only): the `125938` Fremen tax miss (SpacialGuildBribe g6003, 591 of 635)
  was not a late need: `taxpre` stk 607 < 635 at g5880 was covered by net production (+0.74/s, `snap` spi 681 at
  g5970); ~98 Spice then left in g5970-5979.7 with no `tsend` / `tin` / `qhold` row (a Contraband quest suspected,
  unproven), `tneed` opened on the next pass (g5980) and every partner was at war or the leader (`nopartner`). The
  first `tneed` of the 8 other (faction, tax) pairs opened at rem 260-269. `tdec` gains `nw` / `nl` / `nh` / `nr` / `ns`
  (partners skipped: war / leader / open offer / engine / no surplus); `spstep` (`taxprobe.py`) logs a Spice stock fall
  over 10 inside TR_IN_WIN. `tcand` logs only a partner that passed every filter (125938 had none). Check: `spstep`
  with a Spice give / `qhold` / `tin` in the same 10 s, else an unlogged sink; `nw` = the other factions on `nopartner`.
  Agents on: a truce for trade before a shortfall, the SmugglerBlackMarket Spice buy (300 Solari -> 150 Spice).
  Built (137) (78dbc6d, unrun; refines 35d7d0c / 464f793): the public Authority ledger (`vheg` `sk`) started at
  VH_AUTH_CAP 500, the killplan start; a normal match starts at `faction.startResources` 60. `125938` Atreides `sk` 500 vs
  `econ au` 64 at g10, still 112 over at g7370, so every guess capture read as affordable: at g6820 `fin` 4 (live PA +
  a guess 1800 village) while the real finish was 22.8 days (the tax at `td` 22); `elr` 3-4 vs `kl` 11 gave `rej kill`
  and the members dropped from level 2 to 1. `hegfinish._scan_captures` now starts the ledger at the faction's stock at
  its first scan (60 normal, 500 killplan). Ruled out: a deadline bounded by `td` (000633: taxes-only read 105 vs 53
  real). Check: normal-start `sk` within ~60 of `econ au`; `fin` near `td` with no capture live; `vplan` stays `press`.
  Built (136) (02ba896 + 24d30c1, unrun; refines Built (124), 07f451c / f2c3768): `125938` Harkonnen g5274 disbanded 13
  of 17 units at stock -5 on an instant net trough (-77; `soln` swings -102..+168 in 30 s, mean ~+45); the 960 Solari
  drop at g5059 was our own CHOAM stake lot, not a building. Fremen g3978 and Smugglers g1648 / g2527 shed units of
  Pillage orders in phase 3-4 (the commit test needed phase >= Action). `solcarry.solari_carry` is now one structural
  net (time-weighted mean over NEED_DAYS days, maps `solema` / `solemt`), read by `sol-recruit`, `sol-balance`,
  `upkeep-pick`, `uhq-goal` and the `chstake` `path_check` funds; `sol-balance` sheds only -(structural net +
  stock/NEED_DAYS) and credits each disbanded upkeep at once; an order from REGROUP on is committed. Check: `soldis` /
  `solgate` net is the structural one; no `soldis` a few Solari below 0 with a positive mean; no committed unit shed
  while uncommitted remain; no `solgate` refusal in a one-day trough.
  Built (135) (94d436a, unrun; closes the held "Authority at cap while capture mode is power-bound"): `125938` Fremen sat
  at Authority 500 g5032-6849 with 13-19 free armies: vanilla's Annex pick drew enemy Lardah / Tab-Al'nit / O-waz /
  Sadram (`ascore` s 310-800), the launch gate refused them on power (`sfc` fc 30-57 < SIEGE_FC_ENTER, ~37 rows), the
  gauge decayed and the same village was drawn again while payable neutral Za-Al'esek / Tuoin waited; Harkonnen the same
  g6000-7500. The 14 / 19 under-supply read was the post-fight Resupply (g5133-5184), not a drain. `siege.emit_fc_bar` /
  `emit_fc_ratio` (gate 1d) are shared with new `rules/annex/powerdrop.py`: an enemy village (not a base) under the
  gate's bar leaves the Annex pick while another positive candidate stays; the pressed village and the capture focus
  stay; the ratio is read live each fire. Row `apower`. Check: no repeating `sfc` Annex rows at Authority 500 with a
  payable neutral, a neutral Annex launches, a leader village that passes the bar still launches.
  Not a research gap: Fremen's `RR_P_AUTH` was served (`rsteer` HighCommand req 16 g1894, done g2768) and rightly
  withdrawn at the cap (`auth_bound` false: the stock covers every Annex).
  Built (134) (479224c, unrun; refines 26502f2 / bb600b8): `125938` Atreides sat at its 650 Influence cap g5743-7486
  because no sink of ours had a price: every usable charter was held or chosen (`nosurp` elig / chosen, `ne` 4); the
  Governor was shut by Standing (419 at n9), then by `LossOfRights` at n10 (all charters revoked; Atreides' own 750
  ballot was `lost` against an estimated 845, the real total was 125); `el` 1 only after the Eye won at n11 (g6614).
  After that a Judge duel (+17 a pass, `cs` 30 -> 196) was met with one +1 click a pass. `infplan.emit_charter_reach`:
  the charter target carries the other seats' remaining click reach, paid only from the spare above the floor. Check:
  `surp` `want` above `cs` + 1 on the first behind-pass, no `cnest lim charter` flip back to the rival. Agent on: the
  `lost LossOfRights` reading, a `cap` field on `cnf`, vanilla's 100-Influence cancel of a resolution against us.
  Built (133) (dfb0775, unrun; refines aac24b5): `125938` g7460-7505 Fremen held Lardah at `pr` 30 under Atreides'
  Cease Fire (`cfire` left 85, walk 24, why gauge, `footsg` ni 8-10). The O-waz pivot the analysis named was refused by
  the launch gate (`sfc` fc 0.96 < SIEGE_FC_ENTER 1.2), the other nearby villages were `untgt`, and the camp already
  frees all but CF_KEEP_N armies, so the wait cost little. The old Action choice priced the walk to the nearest village
  not ours without asking whether it could be taken, counted the walk twice and ignored the alternative's own capture
  length. `rules/cfire.py` now compares staying (left + the gauge still to fill) with the best alternative's finish
  (one walk + its capture length, neutral 1.5 d / owned 6 d); an alternative must pass the siege forecast at
  SIEGE_FC_ENTER, else `noalt` (wait). Rows gain `stay` / `alt`. Check: `why=pivot` only with `alt` < `stay`, then an
  order on the new target within a few s; `why=gauge` with `stay` <= `alt`; `noalt` when nothing passes the forecast;
  the forecast in the scan costs no visible frame time.
  Built (132) (08da5e4, unrun; overturns Built (114)'s sale): `125938` Harkonnen looped 63 times, buying 310 shares
  for 15,846 and selling 315 for 10,336. The seller was our own `path_check` (every `chtx` sale q -5, our lot; `_txn_rows`
  labelled sales `ai`), not vanilla, whose `checkCHOAMShares` is skipped for our AIs (cb3e6cf). The start test read
  income over CH_NONE days and priced the run at CH_IMPACT 0.75 (+6% for 40 shares) while the quote rose 25 -> 34.7; the
  test then failed, the stake sold at ~0.57 of the buy quote, the pool refilled and the run restarted. `rules/chstake.py`
  now never sells: a run starts and continues only while quote x mean exp(CH_RUN_IMPACT 10 x kb/total) x kb is paid by
  free Solari - war Solari - CH_KEEP_SOL plus net income over the run's own 25 x kb/total days (the same-direction
  cooldown), else `why=path` (hold). Check: no `chbuy why=sold` and no `chtx` q < 0 for our AIs; a started run reaches
  `sh1` >= 10% of `tot`; the `chtx` `px` rise over a run stays near the model (CH_RUN_IMPACT is from one match).
  Built (131) (fd592c3, unrun; refines 7dbb60a): `125938` C12 g7206 Atreides led DuneGovernor 870 v 688 (`cnasm` ld
  Atreides, lv 886, sv 688); with `obj` diplomatic_congresses the 20-vote ballot needed room, and `emit_shed`'s leading
  pass (`lgl` = `exr` - `shd` = 20, `shd` 0 without a deny) zeroed the whole Governor ballot (`cnact zero fl room`); No
  won 688 to 16 and the Governor was never held. `councilsteer.emit_shed`'s leading pass now spares a leading charter
  ballot (`HResolutions.isCharter`) when the objective's ballot is no charter: a ballot that wins a charter never funds
  one that wins none; deny / pursue (`tr` the Governor) unchanged. Check: no `cnact zero` `fl room` on a leading
  charter ballot unless `obj` is deny or pursue; Governor `cnr` Yes kept.
  Built (130) (f33c623 + 6fba72c, unrun): Smugglers' second Underworld HQ never landed in 112940 (`uhq.py` Weigh
  approved 515 passes with one HQ, none installed). Our rule only weighs; vanilla `checkUWHeadquarters` installs, and
  its Solari cost line `compareGoals("Solari", ..., prio 2) < 0` returns silently (net vs `prodGoals` + stock vs
  `stockGoals`, by aiType): Smugglers' net was 4-10 a day by g765 and below 0 from g2295, so 512 of 515 passes were
  refused before a host was picked (replay of the data goals). Hosts were not the cause (`uhqp` kept 1-26). New
  `rules/uhqgate.py`: `uhq-goal` overrules that refusal only while the Solari carry (`solcarry.solari_carry`) less the
  price 50 x (HQs + 1) / NEED_DAYS stays >= 0 (the HQ has no upkeep); `uhq-try` logs the install's EReason. Rows
  `uhqgoal` (van, sol, net, carry, after, au, rv), `uhqtry` (rs). Check: `uhqgoal` van < 0 with after >= 0, then
  `uhqtry` Success and a second HQ; `after` < 0 all match = the Solari economy blocks it (Built (124)). 125938: Smugglers
  ended with 21 HQs; its 26 MissingResources were the stock under the price (closed by the `uhqgate` stock condition).
  Built (128) (de54789, unrun; closes Built (126)'s raid item): a strike member's raid leaves the leader's other villages
  to the strike. `rules/raidlaunch.py`'s candidate scan calls `vs_yield` (the strat press's predicate: the member's own
  fresh `bcvsf` post naming the leader's V) after the main-base skip; neutral and non-leader villages unchanged, a
  village with an order is no candidate (an occupation under way finishes), V stays held by `bcffc`. Evidence (112940,
  pre-strike build): 326 raid rows on Atreides villages, 87 `refuse weak|ready` on Alifras, Gur-nun, Mimwahad, O-waz,
  Aynha past every candidate filter. Check: with a strike on, a member's raid `start` / `refuse` rows name V or
  non-leader villages only; the strike lands with its full packs.
  Built (126) (d72decc, unrun; refines cc8f8b5 = Built (120), no earlier rule overturned): the village strike's three open items.
  (1) Arrival sync: the members' gathering points lay 140-290 from V and one `bcffgo` launched all, so packs landed one at a
  time. `vs_walk` posts each member's longest pack walk (`bcvsw`: distance less BC_AT_RING over `getSpeed`, the go's clamps),
  `vs_launch` posts the longest among the gathered packs (`bcvsd`), `vs_shift` makes a member's launch = `bcffgo` + (that - its
  own); the existing launch / supply gate stay, no second gate. (2) Level 2, phase 0: `vs_l2` (muster, after the chain pick
  ends with no village) re-enters the pass as a striker for V (`vs2`) when the entry bar is unmet (`bcrr` fresh < 1) and no
  candidate waits on Authority (`ncost` 0); never with the muster able to start, so no muster / base strike is held. (3) Strat
  press: `vs_yield`: a strike member presses no leader village but V (pick `bkp` candidates, keep `drop why vs`; an occupation
  under way finishes). Removed: the press's free choice among the leader's other villages for strike members; raid's own
  leader-village launches: Built (128). Check (`normal` match, level 1-2 vs a leader): `bcamp vstrike` with
  one `tgt` also from a level-2 member in phase 0 (`footx` why 5 just before, `bcrr` < 1); `footgo` rows of the members
  within the walk difference of each other and `footsg` n > 0 from 2+ members within ~30 s; no `strat press` / `raid start` on
  a leader village other than `tgt` from a strike member; `strat drop why vs`; no `bcamp phase` 0 -> 1 delayed by a `vstrike`.
  Unverified: the frame (`build_bk_campaign` +~150 registers), the second run's `be_d` re-entry in a live pass, the speed /
  distance walk model against the real arrival, a re-launch at the window's end while a late member still waits (it pauses
  its send until its own time).
  Built (125) (e85357c, unrun; refines 1be14e2 / Built (121) and 4ded5fa `rvq`, the hold rule unchanged): one reservation
  ledger. The 112940 Atreides drops (Plascrete 463 -> 37, Solari 1251 -> 260 g3490-3552) were the Hall itself: Success
  pays at once, `bstart` is logged ~240 game s later (Hall paid g3545, `bstart` g3784); Plascrete is only ever a building
  cost (data). The leak was our CHOAM stake reading only vanilla's `sres`: Harkonnen bought five lots g905-925 (Solari
  1241 -> 493) while its Hall (1000 Solari, `rwait` w 4) waited, Hall `bstart` g1947; Smugglers four lots g1862-1877
  (1813 -> 717) with its Hall held, never built. The record covered only short resources, so the Hall's covered 1000
  Solari had none. Now a waiting pick records its whole cost (`rvc`, `reserve.put_cost` / `held`, also from authbuild
  and mainrank); the stake's `free` and the trade keep (`aimod_tgive` extra) subtract held Solari / Plascrete; the hold
  wrapper still yields only to a shortfall (`rvq` > 0). Check: `chbuy free` = Solari - `sres` - the waiting pick's
  Solari; Harkonnen / Smugglers Solari stays >= the Hall's 1000 while its `rwait` stands. Unverified: whether recruits
  or operations spend held stock (no row showed it; that Check would catch it).
  Built (124) (07f451c + f2c3768, unrun; refines the RES_VALUE reading of Built (112); the CommandPoint `prodGoals` patch
  "max out the army" stays): 112940 Fremen Solari below 0 g1590-6090 (-1034), Smugglers g2550-5880 (-1289), `soln` ~0;
  41 / 29 buildings started in debt (+519 / +309 Solari a day; MissileBattery x14, RecruitmentOffice, ResearchHub): the
  econ score priced only producers of valued resources, a vanilla filler pick (-3..0) never carried its upkeep. A
  deficit breaks village buildings and makes units desert (Built (123)). `rules/solcarry.py`: carry = net + stock /
  NEED_DAYS; upkeep-pick (NaN why `carry`; non-producers pay upkeep at the Solari value), sol-recruit (CommandPoint +1
  when carry < the cheapest unit upkeep), sol-balance (in debt with net < 0: disband least power per Solari; committed
  armies, i.e. march member, live claim >= P_RAZE, order in Action, last). In a real base siege (`own_base_siege`, now
  with a forecast leg: our side does not hold) recruits are never refused and committed armies and armies within
  SIEGE_NEAR_R are no candidates, so armies away from the fight are shed first (user: wear them down and re-recruit).
  `need.py` reads a debt. Check: `soldis` / `solgate` / `esteer` why carry|upkeep / `sgfc`; no `bstart` in debt;
  `snap sol` >= 0. Unverified: the 10-day carry horizon, upkeep counted from construction start, the forecast on an
  early raid (Smugglers' first Refinery g613 on a passing raid). Not built: selling a building (no worth reading).
  Built (123) (c066f16, docs): the 112940 Smugglers Spice collapse (`spp` 58.6 -> 0, g4110-5100, then the missed Spice
  tax of Built (118)) was the Solari deficit, not harvesters, villages or a worm: data `SolariDeficit` breaks village
  buildings (alert `BuildingDestroyedDeficit`) and makes units desert. Both Refineries fell (vanilla `null harvester's
  refinery` g4091 / g4190, `ostat ref` 2 -> 0, `structs` 12); Smugglers sat below 0 Solari for 3000 s, Fremen 3840 s,
  and only those two rebuilt buildings with no logged demolition. The 960 s rebuild was the `bstall` ban on a pick
  waiting for Plascrete, which Built (121) already ends. The deficit goes to the Solari carry. Check: `ostat ref` back
  within ~300 s of a drop; `snap sol` >= 0.
  Built (122) (83578ce, unrun; refines 75c3986 / Built (99)): 112940 Smugglers finished last (15.9k vs 22-28k). The UHQ
  sink was not the cause: one regular UHQ stood all match (id 7056, g637; `uhqpass` n 1 in 585 rows; the 103 `uhqx` rows
  are its extension scoring, the 107 `uhqp` rows placement calls). Authority was income-bound (`aup` 6 a day, Annex
  76-259 = 25-45 days), the armies supply-bound (water 8-16 a day, `ms` 90-130, `trippick` cst 120-140 > cap 103, then
  NotEnoughArmies). `pillcost` refused all 90 Pillages by construction: `lost` >= village Hegemony 800 against `gain`
  166 whenever the Annex is payable by the finish (`d` 307-319 days). Now `pillage_dear` horizon min(finish, PILL_DAYS
  90, the `Pillaged` trait's life); a village the last Annex scoring pass did not list (`acsc`, `rules/annexstamp.py`)
  is free; the pass's pick (`acbs`) keeps the full price; other candidates are free while the others (`acnn` - 1) cover
  reach / cref. Smugglers' grow owner asks Illicit Methods (`research.GROW_EXTRA`). Check: Smugglers `rsteer` picks,
  `raid` act launch on neutrals, `pillcost`
  rows only for the pick. Unverified: `others >= reach / cref` ignores supply reachability.
  Built (121) (1be14e2, unrun; refines a383747's days-left horizon): 112940 main-base buildings: Fremen none, Smugglers
  g6783, Harkonnen Hall g1947, Atreides Hall g3784 with 11k idle Solari at the end. The reservation horizon was the days
  left to the finish (`rwait` left 632), so Solari was held for ~0 income; `BSTALL_RES_T` 300 s banned every Hall wait
  (15-17 days at +30-35 Plascrete; `bstall` Hall r 16 for 344 g2330); the Hall's own decaying score was held off its own
  record (`rhold` sc 435 hs 437); vanilla scores a main-base building 0-17 against village buildings up to 41. Now
  `reserve.py`: a pick is held only when its worst shortfall / net is within RESERVE_DAYS 20, an in-horizon pick restarts
  its `bstk` streak (never stalled while it saves), map `rvk` lets the holder's own kind replace its record;
  `authbuild.py` notes only in-horizon waits; `rules/mainrank.py` (`main-rank`, row `mrank`): a `Main_*` pair payable
  within the horizon scores max(vanilla, 0) + MAINB_RANK 45 and holds Plascrete / Solari from village buildings. `rwait`
  gains rs / q / st / rv (vanilla reservations). Check: `rwait w` <= 20, `mrank` rows, no `bstall` r 16 on a `Main_*` pick
  with live `rwait`, the first `Main_*` `bstart` per faction well before g1500 with Plascrete -500. Unverified: why `bres`
  Hall read r 16 at sol 1748 / pc 675-739 (suspect vanilla Plascrete reservations: read `rwait rv`), why the g3784 Hall
  showed no 500 drop; whether +45 starves the village economy (tuning, live).
  Built (120) (cc8f8b5, unrun; extends 70850b0 and 24e39f4): coalition village strike (`rules/bkcamp/vstrike.py`).
  112940 H / F / S level 1 vs Atreides g5270-6881 took no village: level 1 captured only toward the base (`footx` why 5,
  pb 150-600k vs pn 500-1000k; `bkpress` best 20-112%, hw 0; `raid refuse weak` M 22-480k vs H 520-870k, n usually 5-15
  of nr); the partners' power was posted, never brought, while F + H + S held 1.1-1.3M free. Now one leader village V
  for every member (map `bcvsv`, ndland / (1 + HEG_PREF x vheg)), the whole stack (no BC_ATT_K / BC_ATT_R, the supply
  leg is the limit), the power test and the pack launch count the partners' fresh free / gathered posts at BK_PRESS 1.2,
  one member's launch is every partner's, a partner's siege of V is backed, no Annex cost test (Annex, else Liberate,
  else Pillage via `footalt`). Level 1 only: no base strike is blocked. `_ff_power` adds `aimod_cover` (turrets) to H for
  every foothold / step capture (`footcap tu`, `jc`): Haddad g5415 P 444k vs H 234k lost 14 units to 5 MissileBatteries.
  `footdiag.py` holds the `footsg` row (size rule). Test trimmed to a run check (8d0fe5a). Check: `bcamp vstrike` one
  `tgt` for every member, `footcap jc` > 0, `footgo` then `footsg n` > 0 from 2+ members, `footann` / `footalt`, the
  leader's `vheg h` -800 at the capture, no `footx` why 5. Unverified: 1.2 x H may still not pass (read `footcap` P / H /
  jc), the `bcffv` claim flips between members.
  Built (119) (90870c8, unrun; refines ec6d8bc and 7758832, and Built (89)'s okc skip): all 9 Fremen Annex cancels in
  112940 (`end` Cancel `src unitMicroManagement` g1216 ... g4907) had a `sinc` row the same second (fc 15-70 < 75, 1.4-3
  s into a 45 s capture); not Resupply or life (the Resupply `order` follows the cancel; `retreat disengage` 10 s later is
  an after-effect). The `sinc` forecast over a flat 60 s (r 360) counted Atreides armies parked 291-330 from Eynun.
  `heal/siegekeep.py`: horizon min(SIEGE_INC_T, `_cap_rem`), radius remaining x 6 >= LOCAL; stacks within 250 still end
  it. `stop` rows carry `rc` (`heal/rcause.py`: sinc / disengage / trespass). `raidlaunch.py`: a leader capture (`fcap`:
  forecast capture or `pa_near`) outside our `choices` / `akeep` / `alonev` / foothold is no `skip annex` (710 Fremen /
  349 Harkonnen skips, 6 raid starts all game; Atreides took 9 villages by Peaceful Annex). Aynha was out of supply
  reach (cst 522 > cap 348). Check: no `sinc` fc < 75 with the nearest at-war army beyond remaining x 6, neutral Annexes
  `Success`, `stop rc sinc` only with a `sinc` row, `raid start` on fcap neutrals before the leader's `pstart`.
  Unverified: "not in choices" as "the Annex cannot run now", the `rc` bytecode, a Pillage landing before the 150 s
  `pstart`; risk: more neutral Pillages doubling our own later Annex cost.
  Built (118) (5dd8a06, diagnostic only): the 112940 Smugglers `ImperialBribe` misses (g4501, g5251) were not the hold
  or the exchange: `snap spi` sat at 415 (not sold, `spxhold` g4091 tr 42 -> 84 did its job), raw production `spp` fell
  58.7 -> 29.3 -> 0 (g4190-5160) and `pool` was 0 because every partner sits just under its own tax. A miss takes the
  whole stock, so selling an out-of-reach stock is right; Spice cannot be bought with Solari. Ruled out: "vanilla sold
  all the Spice", "the hold gave up too early". New row `spxout` (need, cov, pool, rem, pd, stk, cost) inside the tax
  window when the tax is out of reach. Check: a miss with `cov >= need` in `spxout` is a real hold bug. The production
  collapse itself is with its own agent.
  Built (117) (68f98ee, unrun; overturns f268f14's pace prior, extends 35d7d0c's `VK_FLOOR`): 112940 Atreides led g5270
  -> win g6881 with `elr` 54 -> 0; H / F / S read `kr` 538, `kd` 672, `rej kill`, `disrupt`, level 1, no base campaign
  in 1600 s. `VP_FULL_D` 527 (23 hp/s x 11% duty from three no-kill matches) priced every fresh kill past a normal
  finish; `KILL_DAYS_DIV` 200 hid it in every killplan (its thresholds comment is now a scenario-lever note). Evidence:
  20 archived campaigns, 733% of a base in 704 days = `VP_PACE` 1.04%/day (96 days a whole base); kills 211827 (26 d),
  030945 (31 d), 221611 (96% in 52 d), 173548 (71% in 28 d); damage persists between strikes (regen needs the
  SpacingGuildRessources window). A hegemony leader's plan now also stands while the campaign's next strike (`lnd`:
  assembly, pre-strike days, the go due or the 19-day `VP_REARM_D`) lands within `elr` (mode `press`, `vplan kl`,
  `VK_FLOORL` against 1/2 flips); `disrupt` only in the last days. CHOAM / Governor leaders unchanged. Check: `vplan`
  mode `press`, `kl` <= `elr`, `bkill` level 2 and `bcamp` rows right after the crowning; no level flip. Unverified: the
  normal-start pace (the evidence is killplan matches), the post-strike `lnd` read.
  Built (116) (26502f2, unrun; refines 9220c71, bb600b8, ba36a91): 112940 no Governor in 11 councils. Data: the Governor
  asks Standing 450 + one charter (the others 250 / 350); Atreides reached 450 only at g6013 and never clicked it
  (`cnobj` none / watch, the surplus buy skipped the Governor). The flat floor `CN_SURPLUS_KEEP` x cap (487 of 650)
  starved the buy (`nosurp keep` / `cost`), and the whole-field No bloc on a sole candidate (bb600b8, govlead 065454 at
  caps 1200-1500) refused buys the field never contested (observed No 42 / 103 / 6 against ~300 usable). `rules/
  infplan.py`: one floor for the charter buy and the Standing pact, max(reserve + PANNEX_INF, 0.75 x cap - income to the
  next council). An eligible faction with no objective bids on the Governor charter by investment (the user's rule); the
  charter opposition counts only an eligible rival. `SP_GOAL` stays 250 (450 is Embassy income, pacts give +4). Not
  built: Influence on a rival's resolution at the cap (ControlledMarkets #11; the beneficiary is unread, ruled out).
  Check: `nosurp ic` / `flr` falling toward the council, `surp r DuneGovernor` once `cnest el` 1, `cnobj hold`, no
  `lost`, Influence under the cap at each `cnf`. Unverified: `getCachedResNetProd` Influence is per day.
  Built (115) (0e36a58, unrun; refines 71cad88c): 112940 `pdec Smugglers -> Atreides blocked why bk r 16` is
  `MissingResources` (inf 35 < war quote 50, then 35 -> 0; the cause of that fall is with the economy reading), not a
  pact block, and the chest held Influence for that unpayable war while Smugglers was at war with coalition members
  (Harkonnen, Fremen; truces `wait quote` g5270-6870). `bkill_propose` now proposes the truces first: while one is
  pending the chest is the cheapest pact price and no war on the leader is proposed; with none pending the chest is the
  war quote, only when `checkDeclareWar` says Success or MissingResources (another refusal holds nothing). Harkonnen's
  `res` = `inf` g6415-6855 was the council reserve (`cnres`), not a chest; `wait plan` already refused its war on
  Smugglers. Guard and DMZ wars wait (`pdec` act wait why `afford`) while the Annex / Liberate of their village costs more
  Authority than held (112940 g3405 Atreides `pguard` Lardah, `au` 20-36, nothing bought; Harkonnen -> Smugglers
  g4090 / g4880). Check: truces before `bk` in `bkill` / `pdec`, `wrsv` = a pact quote while a truce is pending, `pdec
  afford` rows instead of wars with no capture. Unverified: a partner refusing every truce holds the war on the leader.
  Built (114) (c5681f4, unrun; refines c191387 and 6ed5f51): 112940 Harkonnen bought 100 CHOAM shares (10 -> 100, ~4.5k
  Solari) while the total grew 1000 -> 1364 (generation 0.2%/day), so the 10% line ran 100 -> 136 shares ahead; free
  Solari went to 0 (vanilla reserve 1-2k, war 1.8-1.97k, `chbuy why=budget` from g4917) and it stalled ~29 short of the
  line, where shares pay nothing. `_stake_buy` priced only the next lot of 5. `rules/chstake.py`: a stake under the first
  line buys only while the whole shortfall at the quote + price impact is paid by free Solari - war Solari - CH_KEEP_SOL,
  or net income beats the line's drift inside CH_NONE days; else `chbuy why=path` (hold). Its sale: overturned by
  Built (132).
  The second-line block test also subtracts the war's Solari and the floor. Check: `chbuy why=path|sold` for a poor
  Harkonnen / Smugglers from g900, `dk sale` in `choam`, a rich faction reaching 10% in a `build` run. Unverified: the
  `sellShares` boot signature (bcheck), the bonus has no Solari price, shares between the lines are never sold.
  Built (92)-(113) (c563968; run in 112940 and 125938, no per-entry verdict recorded; the causes are in git), checks
  still open:
  (113) f7accb6 no `footx` between `footcap` and `footann` while `footsg` bs is ours, no `bcgo` near the capture, the
  capture lands within the Annex time. (112) 4ded5fa `rwait`, then `esteer` PlascreteFactory `new` > 0 while `rhold`
  stands, `bstart` factory, `pcn` up; Solari-upkeep buildings not priced down by idle Solari. (111) 68a2729 / (110)
  5966a91 `vheg sk` against `econ au` after each army Annex start / `pstart`, special villages in `pu1`-`pu3`, `fin`
  steady when slots reorder. (109) a383747 `rwait`, `rhold`, no village-building `bstart` while a record stands, the
  pick's `bstart` within `w` days, +100 pairs still built. (108) a265114 `stay why occupy` after `footann`, no Resupply
  `order` for in-range armies, no second `footann`. (107) 07f071e `rsteer req 32` with `eta`, then `bkden eta` > 0 on the
  other members. (106) 101c9af the leader's non-military `esteer` pairs score normally with no army near; `sgnear`,
  `sphold`, `rsteer req 8` at ring fights, `bdone Main_Command`; live only: LOCAL's warning lead time. (105) fa2e233
  `gomc` mo near gp, `kgohold`, no M -> GFAR flip in the start pass. (104) 4d417a7 `bkden eta`. (103) 722a5e9 `cfire
  src` camp rows, `footsg` `ni` falling with one army kept in range. (102) 0194b13 `kfbad keep`, Annex `nolaunch`
  NoAvailableArmy for a `gofoot` member. (101) bbb9094 `acand` / `raid` rows on `pu` villages for members at leader
  h >= 20k, no `bkill level` flip within ~150 g. (100) 271090d `aauth`, `ahold`, a hall `bstart` within ~300 s, `aup`
  +30%. (99) 75c3986 `raid skip why=pillcost`, the village annexed soon after. (98) b8920ac `qhold` rows with `late` >
  0, Fremen `taxat` ok 1 and `hadd` ImperialTaxPaid, `tin` why `tax` through the due time. (97) 3289c71 Fremen `rsteer
  req` 32 while `trippick` `cst` - `cap` is ~100 or less, `areach` n falls. (96) 704b7ad `cnact` act `terr`, `hadd` next
  council. (95) 17faba5 `bkden` `ip` rising, `acand` rows in a why-5 wait, a why-4 save still drops. (94) b9faec3
  `uhqpass`, HQs stop near 8-10 when <= 40 days remain, Annex count up. (93) fc39f91 `cnact` act `prop`, then `vote`
  obj `propaganda`, `aup` +30% for 20 days. (92) 8182db9 `rsteer` pick HighCommand `req` 16 while au < `acand` cmin,
  `aup` +20% after.
- Pushed 84e362b (checked): Built (45)-(65) and the tax probe; `082449` (killplan): Atreides won g3751. Forced peace
  (Atreides on Smugglers g1430; 1c11801 docs only): unrefusable and unbreakable (REVERSING "Forced treaties"), `dwar`
  at the first BK_T tick after the 300 s; do not reopen without new rows. Built (66)-(82), checks still open: (67)
  7758832 a neutral-`tgt` `sinc` before the first `uleave`, none on neutral Annexes that end Success; (69) ad646ed no
  `raid start` on a neutral guess slot; (70) 6ed5f51 `chbuy why war`, Harkonnen's Solari above ~8k through g2000; (76)
  ba36a91 `pdec` truce why stand at the cap under 250, `cnf sd` +4 per council; (77) f66efc1 no `vdec iv rej` /
  `bcmem release why go` during a `kstrike`; (78) be0812e no `raid start` on a payable reachable neutral; (79) b719311
  `pannex` Success on a `pu1-3` village for an Atreides member with another leader; (81) 44bbaac `kroute` `nb` > 0 then
  `rhop` hops clear of `v`, no new `skip starved` / `refill`; (82) 9766b27 `mtrd` -> `kfbad` -> phase 2 -> 3 within 20 s
  of `lost%` >= 25 with `pay%` below, no `mtrd` while base life falls.
- `221611` (killplan, 5930df2): Atreides won g4339; Arrakeen 40000 -> 1593 (4%), the kill lost (piecemeal entry, no
  finisher at 4%, Cease Fire never cast, Harkonnen's 15 armies idle). The report reads `bcp` `life` / `lifemax`
  (916a755). Built, unrun (checks): 07add1b ring and finisher (`BC_ARR_RING` 130, sqrt-life floors): no `in80` before
  `kstrike`, `onring` `since` within ~10 s across members, `kstrike` not `kabort` below 10% life; open: the defenders'
  armies still fight the ring (Da ~1M vs ring 350k). ff3cc3d Cease Fire on the own base (CF_INTEL reserve, `opcfb`):
  `opbuy` intel >= 500 once a candidate, `ophold` MCeaseFire, `opcfb` ttf falling then `opcast why base`, base life flat
  90 s; open: Harkonnen Toxic Vapors' Intel. 221e6fd / 46b2f0d / 12b58c4 stack reach and `bkden` through why 5:
  `footx` nc > 0 for far members, `footann` on a step, no stack dry on arrival; open: Tab-lab 468 / Za-iel 462 marginal at
  Harkonnen's 230 max supply. 759bb7d `footx` `up` / `ul`, `bkden` while `ub` > 0. c00386c / ce85588 no `dact`
  ArmySiege on a Peace partner's structure, ForcePeace `dtend` age ~300 s. 01b1003 `cgwar`: nobody backs a winner
  that ends its own plan war. 6214920 / a80d885 / 83381a1 (pivot4 rerun): `cnobj watch`, `cnact` `fl free` / `lost` /
  `block` / `zero` `fl room` / `fit`, C8 `sd` vs `ld`; open: `lost` compares raw votes (vote factors 1104 / 1105 / 1142
  unverified). b303022 / 01abc23 / d752092 Hegemony threat picture: `lq` > 0 only during an occupation, `bkill act
  leader` the next pass, Fremen-type `vheg` c1 = that village's days; open: no vision gate on the occupation or
  army-position reads, per-pass cost of the army-distance loop unmeasured. `stay why home` 0 (unexercised).
- `151125`: memory: 134810 and 151125 both settle at ~+380-410 MB per game hour fitted from g900 (`mod log` prints a
  least-squares slope, aab7f8e); whether that is the game: an equal-length vanilla4quiet killplan against the current
  build (TESTBED memory experiment). CHOAM stake (c191387, unrun): stake mode aims at 10%, at 30% only with the whole
  block open; check `chbuy m stake` `bp1` plateaus ~1000, Smugglers' Solari above 400 after g1224 going to units.
  Unverified: the bonus-to-level order.
- Weakest part: armies. Base kills so far: 211827 and 030945 (Atreides destroyed g2922); Atreides still usually wins
  by hegemony (g6881 in 112940, g7504 in 125938). 134810 sieges: Liberate 0 of 5, Pillage 17 of 22, Annex 30 of 36.
- Unknown: play against a human; the release gate (several seeds per revision) has not run.
- `testbed off` restores empty macro slots (no clean `prefs` snapshot); the user re-enters macros (`mod.clean_macros`).

## Next, in order

0. `docs/COMBAT-PUSH.md` (user 2026-12-17, keeping a decisive attack together): items 1-3 built (below, unrun); item 4
   (decisive village / field battles) waits for a killplan match showing 1-3 work, as the doc orders. Judge per the
   doc's last section (one change at a time against the same baseline where the rows allow).
   Item 3 built (8ce9bfc, unrun): `rules/focus.py` `aimod_focus` every `FGRP_T` 2 s per faction: one primary enemy per
   local group on a mission (the campaign's armies around its base; each Military order in Engage / Action), across
   zones; candidates visible, `canBeAttacked`, at war, armed, within LOCAL, reachable by members passing `aimod_leave`
   and `canFightWith`; time to kill from the engine's `offensivePotential` vs armor plus the walk to range, observed
   health loss standing in when it differs 3x; a detachment sized to a quick kill (best army-killers first; siege
   specialists, late arrivals and excess damage stay on the structure); blocker first only when its damage before the
   structure falls exceeds the cost of the delay (a nearly dead base is finished); a stalled focus is dropped. Hooks:
   micro (assigned retarget, holder refuse `fhold`), raze (assigned = fighting), strike (focus preferred). `FGRP_*`
   are first guesses. Check: `fgrp` set / keep / end (why kill / gone / stall, na < n, ttk, dc, dk, T), `fhit`,
   `fhold`, `direct` hp% falling during a blocker kill, no `fgrp keep` trail past 70 from the base, a bait runner ends
   `why gone` then ArmySiege; the pass's cost in the `cost` rows (the slideshow history).
   Item 1 built (756544f, unrun): march membership (maps `bcmg` / `bcmb` / `bcmo`, row `bcmem` admit / release / loss
   with why): an army admitted at its accepted approach Move or wave send (or already at the approach point) is held at
   `P_RAZE` through `_claimed` (so `aimod_free`, hunts, raids, defense / siege picks, joins and `aimod_mission` all see it)
   for the go's life; a refused Move or a skip releases it; the per-pass sweep ends a record on go over / new go / base
   change / dying. The staging radius stays at 65 (`_campaign_owned` / `aimod_mission` kept broad: narrowing them lets
   the rally and the campaign ping-pong 65 claims); vanilla's recruits are not ours to command. Own base (5c2e484, unrun):
   `own_base_sample` keeps our main base's life and its loss rate since the drop began (maps `bcol` / `bcot` / `bco0` /
   `bcot0` / `bcor`; a sample that doesn't drop clears it); the Defense pick at 100 skips a member whose `aimod_rlen` walk
   home outlasts life / rate (`bcmem keep why late`, `home` / `fall`); with no observed loss Defense keeps first call.
   Check: `bcmem admit` per army at departure, `claimx held 90` against 80 / 65 asks, a rebellion during approach and
   during base damage with and without spare armies (no marcher taken; the stack goes on), `skip refill` count.; `keep late` only
   with `home` > `fall`, none while our base takes no damage (judge whether the average rate predicts the fall).
   Item 2 built (89912eb, unrun): `rules/leave.py` `aimod_leave` is the one contact decision for strike (start, join,
   refresh), micro (first, focus-substituted and sticky target) and the raze's return to siege; the siege owns wave
   members within BC_DR_AT 300 of the base; strike's "on the way" slack (STRIKE_R / 2, baseline 9c4f928) is now none, with
   fire-in-place (`LV_FIRE_R` 35, a guess); the go's arrival estimate counts an army only when its remaining route
   (`aimod_rlen` at CONTEST_SPD) fits the strike window and it progressed within BC_ARR_PROG_T; a released rotated army
   waits while its walk to the base reads overwhelming. Check: `divert` rows (act / src / why), strike end `why route` /
   `owner`, `skip why crossing`, `arr` against real arrivals, no front turning back for a tail scout, `divert back`.
1. Run the unseen batch (scenarios below): `killplan` (`footx` / `opz` / `keepact` were not exercised in 151125),
   `pivot4` / `pivot4-b`, `choamcouncil`, `spiceshort` / `spicenone`, `assassim`, `diplocase`, `govhold`, a fast8
   with a goal request. One match each, one at a time. Scenario fixes (93721ee): the pilotcheck row `scenario charter
   grant` must read ok on pivot4 / govhold / govlead, else probe the `charter` console path (the L macro keeps
   `charter`; check their rows too). Built, unrun (checks):
   - cf4f37e / d0fa2f7 (the leader's forecast neutral captures `vhu1`-`vhu3` ranked x0.5 nearer for level >= 1
     members; the level-1 village steer `lvi < 1`; `valuation.py` skips the SPICE_ANY subtractions on the plan
     leader's villages): `raid` start on a `vhu` village, `bklv` rows at level 1, Fremen `acand` on Atreides spice
     villages `s` > 0. 83381a1 `block` / `zero` need a Governor objective (govlead).
   - Annex supply memory (`annex/scoring.py` `sfv` / `sfl` / `sfs`) and row `nolaunch` (f, k, tgt, r): `space why
     supply`, one `wfail` per change, `nolaunch` r with armies in Resupply / Patrol. Open (needs rows): why vanilla's
     idle selection was empty (Arn-Al'nit 49 `space why stuck`; Atreides Sha-dud `nolaunch` NotEnoughArmies g2420-2478).
   - Spice tax: open, the -270 Spice / +2.2k Solari event at g1903-1920 of 233212 (no row, no stock-sale path found).
   - Ballot surplus cut (ea8081c, `councilsteer.emit_surplus_cut`): open, Governor / Diplomatic Congresses ballots are
     not cut; whether CN_CUT_MARGIN covers the vote-scaling attributes 1104 / 1105 / 1142.
   - Treason guard (526f3ed, ef3db96): `dtru` src micro / doact / order / orderend, `dact` why treason, no `dstat` War
     without `dwar`, a ForcePeace under a siege ends with a `dstop`.
2. Base kill, built and unrun (7485895, 8467176, 0608494 / f2c6cb4): kill close (`vplan mode close`, `VP_CLOSE` 0.25
   guess), anvil (`bcamp act anvil`, `BC_ANV_NL` 2 guess; needs a real home-army absence), reach posts (`bcrr`;
   `vplan rch` / `ru` mark the `kd` forecast unreliable, never change the level), `uhqhold` (an HQ waits for a fresh
   denial reading's cost), `footx` `cm` / `sv` / `den` (does the denial reading post for Smugglers?). Commit bar kept
   on the strongest arrival-tested M (a sum rises for members that never arrive, 122247 `skip busy`); `Ms` on
   `kstrike` / `gather` / `kabort` shows what a sum would ask. Supply Drop `opveto` is vanilla's own attempt (by
   design).
3. Fix the rows-contradict items below (Open: seen live and wrong).
4. A winnable campaign strike, the step 4 release gate (`STRATEGIC-PLANS.md`), then a human-vs-AI match.

## Open: seen live and wrong (rows contradict the fix)

- `182515` (normal, 07c724c), found and not built (the loop stopped 2026-12-18 at the user's word):
  (a) CHOAM `choam._stake_buy` takes `want` < one lot as the stake reached: Atreides stopped at 160 of 1649 shares (9.70 %,
  line 164.9) after ~5.7k Solari, then sat on 5-10k Solari to the end; a line stake is done only over the line.
  (b) Diplomatic Congresses ballot `ballotviews._judge_congress` credits +16 per war a win ends, though the voter's own `dmz`
  / base-kill plan or the winner re-declares it at the grace end: Fremen paid 60 (g2401, re-declared g2735 by its `dmz`) and
  260 (g5403, Harkonnen-Atreides and Harkonnen-Fremen re-declared ~310 s later), freeing the race leader; (203) failed.
  (c) `RenegadeControl` villages count as capture slots (`hegfinish._scan_captures`, `pannexsweep._pannex_ok`): Atreides'
  `u1` Sadram g5210 to the end, 172 `pannex` BlockedBy(RenegadeControl) on Sadram / Aynha / Dalval; `fin` ~590 s early.
  (d) `sol-balance` shed Smugglers' Qafdud defence (10 `soldis` g2500) as Harkonnen's campaign on it opened (`bcamp` vd 10
  g2505, `footgo` g2710); it reads no threat on the village the army holds.
  (e) Fremen's O-waz Annex g5789 at `sfc` `ta` 354k while `thp` was 835k and Atreides' 1.0-1.35M stack stood ~130 away;
  `sinc` cancel g5912 with no `sengcut` first ((193) failed); the Gur-nun strike muster fell 590k -> 175k.
  (f) Atreides' finishing Annexes 800+ away (Nunin g6373, Alifras g6662) while Fremen took its Sablat (g6610, `cneed`
  `dm` 876): the finishing bar weighs no home-defence cost.
  (g) No joint strike on the leader: three coalitions g4730-6750, Fremen `footx` why 5 every sample, `vswait` g5715
  K 334k + gc 605k < need 1.22M while pooled P 1.33M sat at 12 places; each member waits on `K + gc >= need` alone.
  (h) Atreides' 14-19 free armies idle in capture mode g4770-5705 (`footx` why 4, Authority 6-108 vs `cm` 262-357).
  (i) Harkonnen at Odnun. Order 41342 overlapped priority-5 Defense 43087 (4 of 5 armies, L59418).
  Order 55306 ended via `removeUnit` amid multiple Defense orders (L70053–70085). Trace the removals.
  Order 68572 ended via `AIOrders.onEvent` on the Diplomatic Congresses peace tick (L91182–91193).
  Separately, the `afu` `stuck` back-off held g5068-5220 with Authority 438-472 over the 444 need.
  (j) Smugglers never scored a Crafts Workshop at Hay-ur after Valuable Trinkets finished (g3069; slot-full /
  `econ._passive_swap` path).
  (k) Influence idle at the cap: Smugglers 46 of 161 snaps from g1800, Harkonnen paid 0 in 11 councils.
  (l) (206) `abort weak` within 30 s twice (Harkonnen g3710, Atreides g4128): H rose 3.6-6x, the start estimate undercounts.
- Killplan `071904` (210e9ee): Atreides Hegemony win g2925. Open: Built (59) / (60) / (74) below; Cease Fire never
  castable (no Diplomatic Congresses ballot); `raid refuse why ready` `nf` / `nl` / `nk` (d1b273c): which of the three
  dominates Harkonnen's `n` 0 of `nr` 4-14; `footx` `eta` (3b137d8): `den` vs `eta` while the real finish is 10+ d.
  Built (74) (3b156b5, unrun): a member's first send landing later than `kdue` by <= BC_KS_SLIP_MAX moves `kdue` /
  `bcgdu` (go.py `ad_set`). Check: `kstrike arrive` `nm` = the members that left; `kdue` moves once per late member.
  Built (59) (ba45de3, unrun): busy owner armies within OWNER_REACH_R count in full in `_owner_armies`; `fightb` /
  `fpw` one pair per order per FIGHT_ROW_GAP 2 s. Check: a launch beside a busy owner stack with H near `sact` `ft`;
  row counts per match; `fpw` still pairs.
  Built (60) (33672b4, unrun): `_rt_march` stamps a marcher's fight (`mex` / `mey` / `met`), `_march_join` sends
  in-fight marchers there. Check: `bkcamp` `dact` Moves of in-fight marchers go to the `mbal` point, none to the ring
  while the stamp is fresh; fewer `loss flee`.
- Govopen `073058` (6d03234): Harkonnen Governor win g1501. Not exercised: Built 48 (`surp`: objective pursue / hold),
  cg4, Built 42. Built (55) (3ee7f66, unrun): CN_PURSUE_MARGIN 10, `councilgate.emit_seat_unbeatable`. Check govopen:
  C1 `fl size` n ~490, seat still won; no post-seat `block` while the deniers' pooled votes are below the holder's.

- Killplan `000633` (8bfc0c0): open (live): muster (phase 1) staging claims (65) still refuse siege picks (`claimx`
  g3174, g3354; 17 Fremen / 15 Smugglers in 020953); freeing them pays only when a muster sits under its bar longer
  than walk + Annex (6 d): read muster durations. Never triggered: `raid skip why rcamp` with a member launch on a
  `vheg` c1-c3 village (1bb57f0 / cf4f37e).
- Killplan `005819` (2af17cb): open: the floor `need` is 14-19% of D (go 6: 330k vs en 0.9-1.1M). Never fired:
  `astall` (985f49c, `annex/stall.py`: check `astall` -> `dstop` src `astall` -> `end` Cancel, no `sfire` `od` / `pr`
  0 over 60 s without one) and the forced-peace release `bcamp nrel` -> `nowar` -> `dwar` (9874e76).
- Killplan `020953` (ef2c1cd): not exercised in it or in a later log: `ayield` (bc1addd), `raid abort why annex`
  (b9126b3), `wcut` (32eb380 / 07bf1b9: only where `sfire` `pr` 0; a wear-based cut needs a second live case), `astick`
  structure (a86f638), `dr_jn`, `rhop` (04bafb7: each `bcmem loss why worm`'s last row). Open: why the first march
  legs stopped ~80 short of the hop target (positions froze g2408-2420; `_march_slot` 5358975): read the Move end
  rows if stops remain. Influence at the cap: nothing to fix (base 200, +200 CHOAM 30%, +50 per Landsraad agent /
  allied sietch with Al-Gaib); ruled out: ranking a full bank first in the trade give (`_pick_give`; drains ~nothing,
  re-tunes 7e54758); reopen only if a faction is refused on Solari while its Influence is capped.
- AI-POLICY.md (3d58a5e compressed it 230 -> 198 kB): a second pass could cut 3b and 5a further.
- Choamcouncil `011037` (1062b2c): open: why Gdak's pick went `sel` 0 (g1532) -> 4 (g1589) at the same req / cand.
- Built, no live verdict yet (govlead 012646-065454, killplan 030945-070433; their other Built items were seen working
  in a later log or replaced). Council: `watch` block (8117b30), `topup` (c30a3a0), `request` / `abstain` (not
  exercised in 033747 / 042317); `emit_shed` `lead` and a `want` 0 deny (7dbb60a: `zero fl room` only when the Governor
  `vote` `pl` < reach, no `zero fl fit` at `want` 0, `topup res 1` matching `cnv`); Diplomatic Congresses `fl pool`
  (d4bf3db), `fl keep` while the rival's own votes are to come (c0b9c4a), later free votes in `need` (e4aee47): no pool
  share against an unplaced rival, no Influence on a lost DC ballot (065454 C8 579 v 575). Open (live): a first mover
  outbid by an unplaced faction (C9); a placed rival's answer bound (CN_TENT_MARGIN 30 vs its `topup` 60); a pursuer
  front-load beyond best + 1; Harkonnen Defense orders cancelled by `unitMicroManagement` within 1 s (56 in 054923;
  vanilla?).
  March / go: `vret` `nm` > 0 with `adj` < 65 (040226 g1649, g2196, g2638); `raid abort why starve` (f3504d3);
  `phase` `why paused` (3822bf0); `bcmem keep why raiders` (747d636 / 44772f9); no `vheg` pass with `c1` 0 while `h`
  jumps (3c6cff0); `bcamp act kitfit` (aeb08bf); `LV_OFFROUTE` marchers (693ae85); `alift` (35da128); `footsg` n > 0
  within ~60 s of `footgo`, `mskip` gate (a0e3f6e); a 90-100 % supply stack 600+ out shows `pmx` `gfar` (d325f79
  `BC_VAN_SUP`); `sfc` `bar` 0.75 then an Annex order (b8d7d55); a level-1 member's `raid start` on a leader village
  (4fb1508) and a second member's start on the same `tgt` within ~60 s (ebdeb03; `jn` / `jp` > 0 in 13 of 62
  `bkpress`, no second starter).
  070433 builds: `bkill act leader` for a `heg_contender` that is not the `vheg` top (675967c); `vplan` stays
  `intervene` after the first `kspent`, `kd` ~+1 per idle day (a1731d8 VP_OBS_MIN); no `rcamp` / `race` skips while
  `left` > 90 g (a6afd4b / 4329171); `refuse ready` `ns` < `nr` (f1e4358); no `skip refill` for `bcmem` members on the
  ring, `onring` n 12 within ~20 s (fba3332); no Influence / Spice sale to `soon` within 40 d (8856f73 SOON_FEED_D,
  `dlead`); a besieged special-region village gets `rally act race` / `commit` / `here` at forecasts 0.5-1.0 (c174fbb
  `aimod_stake`); `raid refuse why fc` near the contact numbers, no `wfail` `cst` > `cap` (b8d9b9d); no `pa Invalid`
  for non-holders (6cc3edf). 043714 `disrupt` (no code change): do not re-tune the race skip or the `weak` gate on that
  log (`refuse ready` rows were the supply budget; the 122 `skip race` rows hit villages Atreides never forecast).
- Killplan `231522` (3aa49fd): unexercised since: press readiness (aedb302: `bkpress` `wr` while the force is short, no
  `strat drop why weak` age 10 on a leader village, `jp` only from pressing partners) and no Pillage press on a leader
  village (07074f1: `raid` `lib` true). Open: count coalition partners' power at the foothold village in `footx` `pb`
  (b9811a5).

- Elimination adaptation (user: "we need to see how factions addapt to new reality of 3 players left standing";
  8d1d326, AI-POLICY "After an elimination"): seen in 030945 (Atreides destroyed g2922, Fremen won g4097). Open: the
  `elim` / `outro` rows of the driver patch (4489bbc; 211827 stalled at g2318.68 on the end screen) were never read; if
  a match stalls again, dump `Game.get_pauseReason` and the window class.
- Own-base defense (user quote in AI-POLICY "Base siege spending"): Cease Fire on the own main base (47bfb99,
  `opsbrain/ceasefire.py` 2b, `OPS_CFB_LIFE` 0.75 guess) was never cast live (211827, 030945, 221611): check `opcast
  MCeaseFire why base`, then the base's life flat 90 s. Diplomacy (1254291): `pdec act truce why break` / `act force`,
  `dsend tc`, `peace why peel`, `dstat` War -> Peace, the base's loss stalling. Live only: whether `isFighting` is true
  on a structure under fire (assumed); Corrino's second base unread.
- Attackers under a Cease Fire on the target base (user: "cease fire should stop, so our ai must be smart enough to
  maybe pivot to a village meanwhile or retreat and regroup"; AI-POLICY "Cease Fire on the base's zone"; 8e1423c,
  b829750, unrun): check `cfhold` hold then resume, armies leaving the base for staging, no `bcmem` loss / release /
  re-admit across the block, no `kspent` / `kitend`; the stack back in time (`bcget`); the Smugglers jam accepted on a
  base zone (`opcast why cfbase`). Live only: healing at home under the base's guns (every village near the ring read
  `heal avoid`).
- No-drain ground (user live 1bfa15c: "fremen just gathered at neutral territory for no reason"; AI-POLICY "Land for
  the campaign", REVERSING "Supply drain vs truce"; efbd6e5): check no `gather` row off own ground; armies still arrive
  together (the hold's old reason, a lone army vs the militia); Corrino at truce reads attribute 456 off the faction
  (unverified). Left: `aimod_land` stays own-zones-only (a safe subset: it only over-estimates drain).
- Killplan 194621 (build ff6cbf0): unexercised: leader-captures scoring x `DEN_CAP_W` 1.5 in Annex picks (904bc85:
  `acand` / `ascore` up on a `vheg` c1-c3 village, a member Annex on it before the leader); the foothold hold ends
  within ~30 s of a seen siege (0245d09 `bcffsn`; no `Pm` jump from a held member at `phase` 1 -> 2). Open (live): why
  no `footann` after the Ulval siege (village ownerless g1745). Reopen the one-stack go (c75ce4e) if stacks idle at
  the door (speed too low) or arrive late (too high), `kabort` right after `kdue`, or a late `gfar` member joins as
  single armies.
- Killplan 190306 (build 323a7e2): unexercised: `uhqres` pay 0 while `bklv` n > 0 and an Annex order on a stone
  (c387c04, `UHQ_LV_T` guess); `kring` `sand` 0 with fewer flee / eaten near the ring (865d944); `wchase` rows, no wave
  `micro` Attack(Army) beyond 70 (c71eaca, `BK_ENGAGE_R` guess); no `raid start` on a `footcap` village, `raid skip why
  foot` (6053b3f); `bkpress` `sdm` / `ad` (b3231ce, log only).
- Leader runaway (182854, build 0efd095): unexercised: Crafts-aware press (764feb6: `hw` > 0 on the picked village,
  orders on workshop villages first); `esteer` why `passive` not seen.
- Foothold chain (161849): cancelling an unpaid neutral Annex when the denial reading comes up: ruled out, not
  recurring (of the 4 archives with `bkden`, only 161849 Harkonnen Tuoin is clear; 165117 / 173548 were charged before
  the first `bkden`).
- Go never struck (165117, 173548): cf4be05 / c877616 (unrun): `pmx` `brk` > 0 (Resupply armies in Pm / `pmo`), Pm / Da
  above 1.5 earlier. Open: count Defense / Discovery armies if `mflux` 13 / 14 come back within ~120 s (heal trips stay
  busy, 3 samples); read ring armies' `skip refill` against `hp%` / `su%`.
- Member Hegemony stalls (173548): Instill Fear (fd165e5, unrun; data -10% Annex Authority per `InstillFear` village
  stack, each pillage locks the village 22 days): Harkonnen pillages its neutral Annex pick while the Authority
  shortfall is >= `FEAR_MIN_D` 24 days and stacks < 9. Check: `raid start` `fz` 1 then 2 ~650 s later on the same `ax`,
  the Annex cost ~10% lower per stack, then the Annex; `fz` stops under 24 days.
- Mass (1254e8b, c6c27ad, f7323b2, unrun): check no one-army `wave` `K` rows (`bcp` `n300`, `skip` `bo`); `phase 0 -> 1`
  near g3550-3650 with `strat drop why camp` after it (Pm counts a leader-village press); whether vanilla re-picks an
  army freed by `bcamp take`.
- Leader-village reach (e1cfb05, 4906091, 4c539c8, 140d222, unrun): check an Annex `order` on a steer stone only with
  surplus over the `bkden` `need`, `footann` no later than 173548, `Invalid` falling, `annempty` rows (`dn` > 0
  intended; `n` > 0 with all 0 = vanilla scored <= 0; `ut` / `re` / `st` > 0 ours to review), `bklv` n > 0 with `dm` in
  (`w`, 2`w`] (`LV_RING` 2 x `w`). Open (live): vanilla never listed Tuo-Al'mah (neutral g2352-4360, 150 from Tab-lab).
  Supply Drops vs presses: evaluated, not built; reopen if a leader-village / foothold order cancels at supply ~0 while
  a drop idles in phase 1 with Intel >= 200: then buy a spare in phase 1 and lift the reserve only at `nd` >= 2.
- Leader-village Liberate (3c1d971, unrun; 91 of 788 over 60 archives, mostly cancelled in Action with healthy
  armies): check whether `keepact` sieges (the `strat` keep skips `weak` with no at-war army within LOCAL) completed
  or an owner army arrived; `opz` pause then resume (natural `opz` seen, see check-opzone). Open: the Aldalus stall
  (g3485-3730, `dn` 0, ended by a Cease Fire cast), read from the new `sfire` rows.
- `raid` abort `weak` `H` /
  `M` are percent now; `join` `win` 280 = an enemy-faction village (`siege_window`). `VP_KILL_D` / `VP_KEEP` /
  `VP_DAMAGED` untuned (`vplan kr` 0-2 in 134810 was the `KILL_DAYS_DIV` test lever; `vheg td` is floored days).

## Open: unseen live (merged; the scenario to run is named)

Strategy and diplomacy (`STRATEGY-FEEDBACK.md`, `STRATEGY-EVIDENCE.md`, `AUTONOMOUS-DIPLOMACY.md`):
- Strategy specs: `bench.py new X --tier enabled --focal` pilot (launch block, `LAUNCH DIFFERS`, `win`); `pivot4(-b)`
  (`cnact`, `pdec` st 2 only at war with the leader); `choamcouncil(-nomil)` (`chtx` src, `dk`); killplan `vplan
  mode=asm` in phase 0. Review: a live AI-off span > 60 s; a truce turning point; cache ignores a changed launch sidecar.
- Public-only partner forecasts (`ppt`, council pursue/hold, deny ballot), peace gate passing a pure Guarantee / any
  offer during a siege (`pbs`), `nt`, `cncd`, `cnact ab ak df` (pivot4 rows, `rsv`). No private-plan read of another
  faction remains (`dipobs` `bk` dropped, `joint.py` target reads deleted); `bkcamp/numbers.py` reads partners' own posts
  (`bcpo` / `bcpq`, fd5a8e9). Guarantee of Safety is one-way, one-shot (REVERSING): `stre` = sender gives. Built (6b3db14,
  unrun): `cnasm` per council and resolution, `cnest` `inf` / `us` / `rv` and `why soon`; `dsend` `tc` = the pact's
  treaty cost (whole price `cost` + `tc`). Built (9be4df0, a9fa70e, unrun): `common._bk_partner` = e publicly at
  war with our own target and not with us (humans and non-plan AIs now count), `_bk_split` = another faction publicly
  at war with our target, dmz reads only the pair stance, forecast joint credit for any faction at war with the leader;
  check `bkpart`, `dmz` / `pdec`, `split` / `oa_bk*`, hunt `vp_yes` / `vown`. Built (420c85f, unrun): base-kill kit preparation (Landsraad
  2 agents, Defense Breaches / Burden purchase) goes to the first faction publicly at war with the leader
  (`opsbrain/designate.py`), so `bkland` / the kit `opbuy` show for one member and `bklandx why notme` for the others.
- Trade observation: `dchk` after each treaty send, `uks` lacks the treaty bit when `r` 2, `tradeledger <log> --attempts`
  -> `treaty_not_unlocked`; ImproveRelations on an agreement with no pact is unobserved.
- Trading (1c1cd79; goods pass `aimod_tgood`, adviser `proposeTrade` `aimod_treq`; 151125: the Influence-need goods
  path sent 2 and settled 2, the goal-band trap was fixed in 1f92484): run `spiceshort`, `spicenone`, `goodsshort`
  (`tneed res Solari|Plascrete|Intel`, a treaty-only `tdec own income`), an agreement, a counteroffer, a
  `proposeTrade` request (AUTONOMOUS-DIPLOMACY §2). Open: TR_* untuned; whether the need order (Influence, Solari,
  Plascrete, Intel) loses a decisive purchase.
- Adviser v3 requests (unrun): `gcap` (`rq` 7: `proposeTrade`, `allocateBallot`, probe; `v` 3); `mod.cmd goal request
  FACTION --match TOKEN --observed G --expires G+300` -> `gack` accepted, `greq attempt` + `settled`; same rid
  `duplicate`. `allocateBallot` (`rules/ballotreq.py`, ballot menu `steer/menus.py` from `cnest why soon`): after the
  first `soon` row expect `cnact act request` and `cnv` at that count. Open: whether the goal poll runs while the council
  pauses the clock. A new declaration writer calls `aimod_rpban`.
- Roleplay / adviser rules (TESTBED "Adviser rules live check", `roleplay_adviser`): `gack` x3 accepted, stale / rule
  rejected, `rpon` src adv, `rpoff`, `rpblk` only while active; vanilla actor updates rejected; then a real provider.
- Decision record (fdebb8d): `vdec` (did trg prev why alt iv bind est), `did` on `vplan` / bkill level, `vd` on
  `pdec` / `cnact` vote / `chbuy` / `bcamp` / `raid` / `strat`. `order` rows stay unstamped (the inject hook has no rules
  builder; the review joins them on `f` and the latest `vdec`). Built (6ecbf7f, unrun): `vd` on every trade row.
- Strategy review (75db530): per-faction push-to-victory lines and bad-action ledger (`tools/strategypush.py`),
  binding-obstacle `next:`, window list, `strategyagg` (`summarize_cache`, `--by`), `strategyexp` history store. A
  refused `dsend ForcePeace` (`r` != 1) is no longer counted as bought: Atreides' four g3440-3800 attempts in 134810 all
  failed with MissingResources at `pdec inf` 114 vs quote 100 (fixed 1bf2fbc: sent only at the whole price). `strategyagg` per-group feasible /
  assessed / unknown windows and counterexamples; `pilotcheck <archive>` (and a review block) compares the launch with
  effective boots, controls, start stock (AI seats get `startResourcesByDifficulty` added, Insane +1000 Solari / +400
  Plascrete; the slot none; `Player.finalize`), victory rules. Open (live): one `bench.py --tier enabled` seed, then
  pilotcheck.
- Assassination evidence rows (`opatg` `opatk` `opag` `opinv` `opcsf` `opsurv` `opcell fb/sol` `opvan cf/cn` `opbuy`):
  `testbed on --scenario assassim`; no repeat `opvan` after `cf` 1; no `trap`. At peace (0 `SendAssassin` lines in the
  last three logs): orders reach `phase` and arrival, no loop, no `dwar` after one, no `rpblk src order`. Built (420c85f): `det`
  cancels a held op for a Cell Search only while Solari covers the engine quote (`opsurv cq`; no `opcell why det` with
  `sol` < `cq`). Built (769663e, unrun): `bdone` on construction
  completion (`onFinishConstruction` redirect), `rdev act cut` (a rival's patent), `tools/econjoin.py` (research,
  first_use, build, gear, economy, heg).
- Council: `govhold` (Harkonnen granted the seat: hold, deny, tenure win); `choamlead` (others `disrupt lim money`;
  `chbuy` route then bid, `bp1` > 5000), `choamlead-cd` (`deny gap cd|pool`); a buy past 50% ends the match (exit 4).
  Open: a 5-vote deny margin is thin; deniers on different candidates size alone; `rsv` may over-reserve; backing a
  second rival hands it a Governor clock; CHOAM bid ceilings are guesses (bid affordable only on an early stake).
- Step 3 / pairs: `diplocase` (Influence cap 1200, Fremen 0) for `both sent`. Coded unchecked: `pbk`, plan hold
  (`pdec act wait why plan`), `dtru` src defense|defworm|action, `dstat` before every `dwar r 1`; `pdec why order` seen
  once (103134); `pdec` why `armies` (r 74); `reserve` can starve a dmz war. Built (9d9c61b, unrun): every `bcamp` row carries `tf`, the
  owner kind of the pass's base (`bks.tgt_kind`, `-` when none); check it equals the `vplan` `lead` of its `f`.
- Trade funding / reserve readers (TESTBED checks; `dlead` 3 rows, refused 3). Open: accelerate responses, Plascrete,
  deficit exception beyond Spice, Influence below the council reserve. Invalid agreement sends were vanilla `doTrade`
  (no `hasUnlocked` check), retired for mod factions (151125: 0 `doTrade`, 0 agreement attempts, 0 Invalid).

Base kill and armies:
- Denial reading (6c0e8e9; the hold held in 221611): open: DEN_* untuned. Built (06c3614, unrun): the trip lock takes
  step 2's denial filter (leader village or `FOOT_ANNEX` only while `denial_need` is fresh); check no `sdrop lock why
  trip` on a neutral target during a fresh `bcden`. `sdrop` reserve / emergency key PHASE / SEEN by `camp_base`.
- Joint press (06c3614, 342ff4e, unrun): `jcn` also counts allies with power posted in reach; a shared village ranks
  first by the posted coalition total. Check: two members' `strat post press` on one `tgt` within ~60 s, `bkpress` `jn`
  > 0 (13 of 65 rows so far). Open: posts going stale unevenly; `rw nolist` on live `weak` drops (6b910dc): the 20-289 s
  `weak` drops should read `own` (a live `nolist` = peace / supply / recon).
- Retreat ownership: after arrival the old Flee Move must not block attacks; no stop Move after a strike ends in a
  retreat; no army alternating Flee and ArmySiege; compare strike starts (`n`) with successful `dact` ArmyFight rows;
  a lower `ring` bar on a second `kstrike` at hp < 100 (`kspent` re-arm itself is seen). `rot back` stays as is (6 of 7
  releases in 151125 were `life`, healed 23-37 -> 70-100; the one `cap` army was dying in place). Built (4f98ca9,
  unrun): M skips an emergency-held or Flee-owned wave army; check `pmx` M drops on `rot out` / worm flee.
- Leader-village captures vs the base: `raid start` there in phases 1-3 only by gate-refused armies, `strat drop why
  camp` only at a phase change (0 in 134810). CHOAM: humans below 10% invisible as buyers, CH_RIVAL_MIN / CH_BLOCK_PX
  untuned, no `m block` seen.
- Audit batch: no `strat drop why slow` while a press has a live Military order; no alternating `dact` Move per army
  (`fskip`); `bstall` main-base kinds; `sdem` then a Refinery `bpick` (1 `sdem` in 114800); `dhope` M/H <= 0.84 within
  90 s of a `rally` commit; no start-then-abort `weak` / `turret` hunts; `5b812fb` raider-only contest (Rabnah rebels:
  `hunt` start / abort). A vanilla Annex `stop src <none>` with no `tcan`
  (Hal-Al'fir, 105315) is addOrder's completion closure cancelling an order that shares a unit with a newly planned
  Defense (~0.3 s after its `order` row): row `ocan` (940b5e5, unrun; `by` `bt` `sh`). Left (live): read `ocan`, then
  decide whether the source order is kept as take-keep does. (`aswt` / `ascout` / `acmin` are keyed on the faction: no
  bug.)
- spos / micro ownership: no micro Move / battery ArmyFight within SPOS_OWN_T 20 g of a spos step; `capconflict` fell
  47 / 5 / 17 / 3 / 0 (114800 ... 134810). Built (4f98ca9, unrun): `spos_owned` refuses an army
  target beyond SPOS_FIGHT_R (6 of 24 spos steps in 151125 were followed by one); check no vanilla `ArmyFight` > 60 away
  within 20 g of a spos step. The Flee site does not clash (0 in 151125).
- Worm rides (the thumper-slot fix held in 003120: 0 `wstall InvalidThumperSlots`): Fremen `InsufficientSupply` `wfail`
  after a passed filter (125641 x3, real path >= 1.31-1.33 x the straight estimate): `VSUP_PATH` 1.3 -> 1.5 (48d6c72,
  unrun) and a slot refusal stamps `wslot` so `_ride_reach` credits no ride to that target for `RIDE_SLOT_T` 60 s.
  `rules/vsup.py` `aimod_vsupc` (0fb368c, 08e6eb5, unrun) prices the engine's own walk (`PathGrid.getFullPath` from our
  nearest land, map `vwk`; `VSUP_PATH` is the fallback). Check: no `InsufficientSupply` `wfail` after a `raid start` /
  join launch; no ride-credited launch within 60 s of `wplan` why `slots`; raid / siege launch counts do not collapse.
  Raze of a main base walks on `Structure.get_isMainBase` (878ce78). `check-worm` (`wormtest`): three warned episodes
  per order kind, every `weaten` has `moves`; a walk-back with no `wfree` / `dact` means hook the engine's chase path
  (`222507`).
- `check-opzone` (every cast `ok` 1 with an `opz` row; natural `opz` seen: left 89, 60 rows); unverified: Ability id =
  sheet row index, null caster accepted. Toxic Vapors: one natural cast (Harkonnen, L 64759), VAP_* guesses, read
  `opfail`; casting.py is at 1299 of 1300 lines. Cease Fire: `wait` surviving with gauge progress unseen (1 `drop`
  row; if it ends `Fail` in Action set `CF_WAIT_T` 0). `check-lardah`: `footcap`, `wesc`, g 0 Authority 1500 (134810
  reads 500 without `resourceCaps`); if 500 with it, decompile the start-stock clamp.
- Rebel fights (5b812fb, 88601a1): raider-only contests and neutral hunts size and floor on local H, not the REACT_R
  forecast (Rabnah: Fremen 250-400 away set a 330-780k floor against 90k of rebels); a short hunt member is released via
  `_take_army`; rally skips raider-only sieges; heal holds a fighting army above LIFE_CRIT when local power > RETREAT x
  enemies. Check: `hunt` start without `nogo cfloor`, `dstop` not `abort supply`, `stay`, no `rally` on a rebel village.
- Rally / ownership (2c32df6, unrun): take-keep also keeps a Defense / Resupply / Patrol order of 2+ armies before
  Action when addOrder takes one (`tkeep`; 85 `stop` Cancel rows in 151125); rally leaves a Resupply army below
  PICK_LIFE (34 of 139 rally takes were Resupply(1,1)). Check: `stop` Cancel `src AIOrder.removeUnit(s)` with armies
  left falls toward 0; `dstop` rally `ot 4` only at life >= 0.5; rally `here` / `commit` / `race` near 28 / 11 / 11.
- Rotation (ROT_CAP 150 a guess): 24 exits, 16 survived, 8 dead in 134810 (out at 26-39% life, `in` 50-150 s after
  release, each alone; the base is under pressure ~25% of a cycle); 76a1614 all-on lost 9.26 armies per 1% of base vs
  4.67 all-off. Never A/B'd: run one killplan on a build without rotation (a revert commit) against the same seed. Wave hold vs
  losses: `retreat.adj` is sampled before the hold; trace a member between `kring` and `kstrike` before adding a hold.
- Kit ops: held Defense Sabotage past 430 s (`ophold`), zone target, a 90 s drop vs a spread column, `BC_DROP_IN` 60,
  the `bkdrop` row. Campaign binding: every base read is our own base,
  `camp_base` or `Structure.get_isMainBase` (06c3614 sdrop, 878ce78 ride, 4f98ca9 retreat, b4ed85b victory). Research requests: next owner is an opportunity
  request (campaign owner seen).

## Open: other behavior

- Macro / army audit (govlead 065454 / killplan 061533; Built (43)-(54) ran in 082449): still unseen: Built (44)
  (3ca2c5b) `sdrop lock why trip` on a near Annex / Liberate, no `wfail InsufficientSupply` after it, a capture and the
  next hop at `ms` <= 130; Built (49) (75940f6, 5fac90b) Harkonnen `aup` flat, no `dtrt` agreement while `acand cmin`
  > Authority, `tin` why `auth`; Built (50) (9642e99, 77daf23) `sengref` `part` / `far` / `M` vs `need` (F_Sneak 2749
  covered 236 units in ~257 s with no row of ours or vanilla micro); Built (51) (4a9121f, 2299d5c) `rally race` `rem`
  within ~15 % of the time to the `end` row, no `rem` > 300 (082449: rem 303-535, no defect shown; read the next
  capture's `end` row).
- Turret lethality (`TURRET_H` 1500, guess): no turret sample in `sfire` (`cv` 0). Needs one army sieging several 2+
  turret villages with no defenders plus a main-base siege; take TURRET_H from the excess over the 3.1 life/s baseline.
- Oppression: compare `soln` and rebel armies with a non-casting match on the same seed before raising `OPP_REBEL_DAYS`
  or adding an aftermath term (casts: 39 of 39 Success, no IsInCombat).
- Resupply deaths: compare with the 6.5-8.9% of orders before (`odead` 63 rows); mission release at a life ratio for
  faction fights (live A/B). `NEUTRAL_AT` 60 is a guess; no fight with a "neutral" raider at 60-250 seen.
- Operation reactions decided: no Sleeper
  Agent retreat bias (its zone trait is hidden from the victim) and no Probe Setup vs Fremen (`aiProhibited`, no lost
  fight seen); a launch counting a started Defense Breaches (`_kit_held`) is with the siege agent. Task board is observational.
  Other questions: [CANDIDATES.md](docs/strategy/CANDIDATES.md) (Militia / Border Defense research, contact tension
  step 3, intel memory, peace gate part 2).
- Performance (134810, wall 645 s): our code ~2.4% (`tick`); `hook.unsafe` 0.96 / `threat_heal` 0.80 / `threat` 0.75;
  redir minus vanilla `getEnemyCombatStats` 0.47, `headquarterStructures` 0.30. If hooks pass 1-2% late in a fast8,
  memoize threat / own per game time like `pwc`. Watch: `211441` froze once (`hxd.WaitEvent.update` null access,
  vanilla thread race); if it recurs trace `hxd.WaitEvent.waitUntil` via ailog.json, no guard.

## Open: goals, steering, testing

- Pilot: `bench.py status NAME` / `new NAME --tier pilot --vanilla`; verify stocks, seats, slots; several seeds
  ([limits](docs/TESTBED.md#measuring)). Fast testing: measure speed and rendering independently.
- Steering: capture-only targets (check `gfx` weight, lead, waiting, release against the director); lifecycle live with
  latency (taken village absent from digest `targets`, `ph=N` after a phase event, one `goal_done` / `goal_expired` /
  `target_invalid` per revision, `budget.left` after a rejected `gack`); impact vs autonomous / random on matched seeds.
  Open choices: audience, model, host, steered factions, stances, review budgets, digest source, campaign scope.
- Mixed play: one manual human match (no tick row carries the human's faction); `vsvanilla` 1-vs-3 series. Mod
  compatibility: `modded` scenario live; user decisions: ship a whole `data.cdb` or move the 16 value edits into the boot
  patch; whether `launch` auto-uninstalls a stale pack.
- Remaining `any` log tags (44 of 1818): tag only where a reader needs it.
- Refactors on main 14ada8f (bcheck 0, suite OK, unrun live): `build_retreat` as 21 stage emitters `_rt_*` (e16f66f;
  check the same `retreat` / `sbal` / `bkbal` / `bkdr` / `wzb` rows), `micro._micro_site` one wrapper per
  `unitMicroManagement` doAction site (0ca64b9; same `fskip` `askip` `astick` `ohold` `rot act=hold` rates, no micro
  `trap` rows), `common.py` / `world.py` split (954bef8). One raze match judges them.
- bcheck `argtype` (ed3e3dc; first run: 5 sites per boot, all typing only, fixed 26239d4: hunt `isMoving(core)` casts
  to `ent.Army`, rsguard / leash / opzone pass the Army register to `_move_to`): flags a call argument whose pointer type the callee parameter does
  not accept (dynobj / obj / Dyn into a Virtual without `ToVirtual`, parent into a subclass parameter, bare bytes / Ref
  into Dyn); it catches the tradegoods `compareGoals` fault. Not judged: Dyn into a class parameter, Dyn closures.

## Coverage still needed

Reproduce the case deliberately; if it does not occur, record the missing condition. An unexercised branch has no verdict.
Rules: coalition pressure (BK_SPLIT), joint attack, urgent attrition, ETA clamp, Corrino Pyre, hero rebuild, air / drone /
artillery styles, modded content, water by wind, stall ban, wonder steer, airfield first, `tresv`, Underworld HQ reserve.
Armies: worn picks, desert chase, disengage vs contests, sabotage timing, resupply loop, rally claims, stealth at our
village, anti-air counter, siege memory, far launches after a failed ride, stuck worm plans, concession reopen, capture
guard, raid `behind`, Defense gate + doomed stay, rally reach, capture top-up (`drain` hold), Patrol `there`.

## Ruled out and constraints

- Smugglers' late `trippick` cst > cap (164535, 711 rows) is not a reach-rule fault: 700 were Dismantles of renegade
  bases, 11 the last neutral villages Yein 658 / Eyno 762 off with no stepping stone (a hop costs 200-300 supply
  against 135-175); `cap` was already the drop-lifted one. The stall was power against owned villages.
- `aimod_owner_pw` does not over-count a village strike's bar: armies past OWNER_REACH_R 540 already use the zone
  table x 0.6, and the owner's real response matched it (164535 Atreides `rally` O-waz M 1.04M vs H 1.12M).
- Manpower as a trade good: its InitiallyTradable flag is unset, so a give is refused Invalid (ad927a3).
- A coalition village strike is level 1, plus a level-2 member in phase 0 only when its foothold chain has no village, the
  entry bar is unmet and the chain waits on no Authority (`vs_l2`); the base campaign keeps the base: no muster or base strike
  is ever held for the village, phases 1-3 never enter it. A Pillage of a leader village does not cut its Hegemony (the village stays owned, its workshop runs): the
  strike takes Annex, else Liberate, else Pillage.
- The CP developments score last for non-Military AI types: only a research request raises the cap.
- Launch patched games through Steam (direct `D4X.exe` can report JIT failures on working builds). Keep every emitted
  function's frame under `bcheck.FRAME_BUDGET` (128 KB; a 528 KB one quit the game); `MakeEnum` must match the parameter count.
- Use `AIEntityGroup` for ArmyFight and live order scans, not `Unit.aiOrder`. Read contest state from the structure's
  siege component. Smuggler HQs in hostile zones do not count as home.
- Temporary armies leaving lost fights are deliberate vanilla behavior, unchanged by user choice.
- Do not revive data-only storm avoidance or power-loss cancel constants no code reads. Console `report` is a static audit.
- A main base permits one faction's siege. Direct commands replaced the lead / supporter Raze order (the order-Raze path
  was deleted a1410b4); members muster on their own land because waiting in enemy land drains supply.
- Older campaign runs overestimated arrival power; phase and ring gates differ: check the active gate and travel before
  changing a ratio; keep field defense distinct from base gun cover.
- The muster entry, exit and go read one reach, max(Pm, M) against the go bar (d5ed795 -> d06315d); do not give the exit
  its own bar (a dead band where a muster could neither go nor leave).
- The hegemony finish counts taxes as a rate (1000 per 25 d) past the listed three; no observed-rate window (read the
  opening's jumps; replay over 16 archives MAE 0.25-0.33 at 17-25k vs 0.55-1.28; caf21e9). A sitting leader at the late
  top keeps the role whatever the rate ETAs say; accelerate only when our own finish is no later than the leader's
  (`SELF_RACE` 1.0; an unknown own finish never races).
- Base outranks the village: leader-village presses yield to a live campaign past attrition; only gate-refused armies take
  a leader village (user). The strike mass bar is BC_KS_RING_M x sqrt(remaining life) (damage ~N^2, REVERSING).
- `noRender3d` is removed: no speed gain, it caused the +1860..2456 MB per game hour leak (now +175 MB/h). The slowdown at
  speed 8 is the game (all-vanilla 7.8x -> 4.5x), our code is ~2.6-3% of wall time. Memory growth is not our decisions.
- `hbad` / `heal-dead` are removed: the producer fix is the slot test of heal, Resupply, strand and muster destinations.
  Heal `noslot` with allied sietches (no slot on the army's side) is PENALTY only, not a regression.
- Coalition retakes of the leader's villages are not in the leader's `fin`: a siege on another faction's village shows
  only with vision (REVERSING "Is a siege ... public"); `fin` is one value for every reader. Captures stay in (45-archive
  replay: `fin` median error ~0 at 20-60 d).
- Diplomatic Congresses: never back a winner whose forced truce ends a war our plan keeps (01b1003 replaced the
  open-ballot pick, e4ffaa8); never abstain while the leader can win (151125); never read a rival's private plan.
- One owner per army per order stage: spos stamps its step and micro yields; the Flee Move owner ends at arrival; the
  leash owns its occupier. Do not add another writer; fix the owner.
- A captured leader village cuts its hegemony once (600 medium map, +1000 special region; a level, about 15 days of tax).
- The full-village ban keeps its 900 s expiry (173548: `bstall` r 157 <= 1 per village per 900 s at 43 villages, one
  `rdem`: ResearchHub 1571 -> Marketplace 2100, built within 300 s). Dropping the expiry is ruled out without new rows.
- No link between abrupt defense readings and backward phase changes; no Smuggler micro-None anomaly, unbounded map leak,
  harvester re-entry into a hot field or missing special-village reach: do not reopen without new evidence.
- Vanilla `isEnemy` is `!isAlly`, so truce partners count as enemies in vanilla Defense groups, worm tests and
  Action-phase ArmyFight (handled by `dtru`). A pillaged or liberated village is untargetable 20 days. `buyx` "buy Invalid"
  is vanilla at the CP cap. Offline tests never pin AI choices (README).
