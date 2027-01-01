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
- **Harkonnen 4-Match Round & Fixes (`675e835`, `8f659d6`, Matches #155–158 — 3W–1L, 3–0 on `8f659d6`):**
  - `675e835`: Waived `solcarry.py` Phase-0 `RECRUIT_ECON_HEADROOM` on active `PLAN_LEVEL >= 2` campaigns; blocked vanilla `Liberate`/`Pillage` from pulling `_campaign_owned` armies out of Phase-1 Muster (`armyclaims.py`).
  - `8f659d6`: Scoped `worm.py` `_worm_cohort_rock` to `12s` + `WORM_NEAR`; extended Phase-2 `bkcamp/go.py` `kdue` on worm holds; restricted `spicearb.py` CHOAM-crisis tax waiver to imminent wins before Tax Day.
- **Overnight 3-Faction Run (`27a05a7..b9209e1`, Matches #159–187 — 29 Matches, 0 game exceptions / 0 traps / 0 `rfail` / 0 invalid contracts):**
  - **Early-Game Bully & Fremen Readiness (`27a05a7`, `dabb094`, `5ccd4eb`, `671f073`, `86049bb`, `898a360`):** Added FoW-safe map-aware `tools/rules/earlybully.py` (`Fremen`/`Smugglers`/`Harkonnen`) with `OWN_EBULLY` border staging (`LEASE_STAGING`), `1.10` launch margin, `areAtPeace` truce skip, `90s` `BULLY_HOT_GRACE`, neutral-Pillage priority, and `cover1` turret/MissileBattery filtering. Added 5 CDB-verified 0-FC Fremen comp styles (`DOCTRINE.md`), `F_Special` Mobile Turret `aiLimit: 1 -> 6`, Fremen research plans, and `fremen-ahs` / `fremen-cev` scenarios.
  - **Combat, Siege & Assassination Defense (`dabb094`, `9b1c9ba`, `559ca88`, `117743e`, `56f890d`, `b9209e1`):** Protected worm-ride arrivals & straggler timers (`nsoon==0`) in `join.py` `sengcut`; fixed `sdrop.py` off-base Supply Drop theft; prevented `heal/siegekeep.py` `sinc` from cancelling `>= 85%` / `<= 15s` sieges; allowed active assassination `Investigate`/`opinvr` to borrow & cleanly release closer `bkcamp` armies; protected active Phase-2 `kstrike` wave members from vanilla `Resupply(1,1)` steals (`heal/picks.py`) & fixed crossed-path `build_unsafe` routing (`heal/destinations.py`); gated `bkcamp/go.py` `ks_bar` on on-ring units (`gr_on > 0`); and transitioned `bkcamp/phase.py` `ph=0 -> 1` immediately under `urg=true` when `Pm >= pot_bar`.
  - **Economy, Expansion & CHOAM (`671f073`, `ae3afa5`, `725f18d`):** Stopped `chbudget.py` `emit_assassin_sell` from dumping CHOAM shares during `block` mode; gated `chstake.py`/`chbudget.py`/`choam.py` emergency `m=block` bypass on active deadline (`<= 25d`) or open-share reachability (`ldn <= open + 40`); skipped Assassins in `annex/supplyblock.py` `emit_areach`; added shared `emit_adj_owned_has_kind` + Water floor gating for overlapping `MaintenanceCenter`s (`econ.py`/`quirks.py`); and required real threat/exposure before `build.py` `tdem` demolishes econ buildings.

## Overnight Match Tally (Matches #159–187)

- **Fremen: 8W–3L (73%)** — Wins in `#159`, `#163`, `#167`, `#169` (solo-killed Ecaz `Foliage` + `ebully` wiped ~8 Vernius armies), `#172`, `#174` (`ebully` + `cover1` skipped turreted `Arsval`, worm-rode 14 units into `Mimin`, wiped 12 Ecaz units for 0 losses), `#180`, `#186` (`b9209e1`, Hegemony `g=7,353`).
- **Corrino: 5W–2L (71%)** — Wins in `#161` (1-wave solo `Carthag` kill), `#168` (Economy `50.06%` + solo `Carthag` kill + Base #3), `#175`, `#178` (double solo base-kill `Tabr` + `Foliage`), `#185` (`corrino-gov`, hit 30k Hegemony first at `g=8,201` `blk=1`, dropped `Carthag` to `23%`).
- **Harkonnen: 1W–9L (+1 timeout `#187` at `g=8,190`)** — Win in `#162`; solo-killed Vernius `IxianCore` in `#179`; after `725f18d` econ/Water/Maint fixes, `#184` (`hark-sce`) jumped to `15` structs / `watn=+41.8` (`0` negative ticks) and led Hegemony (`28,622` vs `28,456` at `g=6,770`) before Ecaz's `g=6,805` Special Region spike.

- **Mid-Game Takeover, Hero Protection, Faction Buildings/Research & Muster Fix (`2e0578d..62e0d1b`):**
  - `2e0578d`: `chbudget.py` `sale_only` keeps `plan_stamp` updated and allows emergency assassination CHOAM sales while buying is blocked/on cooldown.
  - `f7d5e02`: `isai.py` `AI_ON_T` 120s mid-game handover grace (`sol-balance`, `roster-upgrade`, `pcdump`) + `doctrine_plan.py` live-army histogram `dstyle`/`dfuel` inference on mid-game takeover.
  - `fda6d66`: Hero (`0.42`/`0.50`) & Ecaz Champion (`0.55`/`0.60`) survival/rotation margins (`heal/picks.py`, `rotate.py`), `E_Hero_1_Skill`/`S_Hero_1_Skill` ability gates (`deploy.py`), and hero rebuy Solari/Authority floors (`army.py`).
  - `df636f5`: Added `Main_SpiceLaboratory`, `Main_NeuralCore`, `Main_MuseumOfUnboundArts`, `AtreidesFremenEmbassy`, `SmugglingCenter`, `RDEM_FACTION_PROTECT` (`NeuralNode`), and CDB-verified Ecaz & Vernius research plans (`test_research_steer.py` validated).
  - `62e0d1b`: Fixed `bkcamp/shared.py` `_claim_member` self-refusal on staged muster armies (`CAPTURE_TARGET == null`) and unified `armyclaims.py` Phase-1/2 non-foothold `Annex` steal guard.
  - `f48608d` & `7addc35`: Prioritized Harkonnen `BRANCH` (`GridexPlane` right after `SILOS`) and `K_HARK_MARTIAL` (`48.0`, `structures(4)` -> unlocks `~g=857`), protected `OFFICE` in `RDEM_FACTION_PROTECT`, and dropped `OFFICE` to `NaN` on full villages (`0` `bstall r=157`).
  - **Smugglers Readiness & Fluid Chain-Pillage (`44c3170`, `c76692b`, `4ed7be3`, `2a5f101`):** Added `smug-ahc` & `smug-fev` scenarios, 5th Smugglers loadout (`Scavenger Swarm`), Smugglers research plan (`CriminalPast`, `UndergroundNetwork`, `GuerrillaTactics`, `UnderworldContacts`, high-priority `OrganizedLooting`), `FAR_ZONES = 2` & `ANNEX_SPECIAL_CAP['Smugglers'] = 60`, Extraction Network tuning (`OPS_EXTRACT_N = 2`, `OPS_EXTRACT_MIN = 50_000`), fluid chain-pillage (`pchain` + `objectivechain`), full `MBUWHeadquarters` `NaN` drop (`0` `bstall r=157`), `opbuy` Intel save (`emit_top_want_save`), and `2a5f101` (direct-walk `vleg`/`chain_walk` supply fix + `CHAIN_REACH = 300`, co-located `<= 150u` chain reinforcement, and `stranded_extract` for already-held `MSmugglingOperation`).

  - **Anti-Human Hardening & Endgame Close-Out (`33abcb0`, `a0a6482`, `8a00245`):**
    - `33abcb0`: Added `320u` early-warning `own_base_siege` (`camp_home.py`, `150k` floor + `0.8x` defender ratio), expanded defensive Main-Base ops (`fieldops.py` + `bkjam.py`: `MCommunicationJamming`, `MEMPBomb`, `MPoisonReserves`, `MToxicVapors`, `MCombatDrugs`), enabled transit `opzone` dodge for non-`kstrike` marchers, and tightened `micro.py` anti-kite (`STICK_MAX 20 -> 8`, `STICK_MOVE_MAX = 6`).
    - `a0a6482`: Closed `peace.py` `peel` leader truce & 1-unit fake-siege `pbs` exploits, added proactive `140u` harvester escape (`memory.py` + `behave.py` `threat_in`), and enabled local (`<= 350u`) idle defense of pillaged Spice villages (`defend.py`).
    - `8a00245`: Added anti-ambush `melt` gate in `bkcamp/go.py` (`BC_KS_MELT_DA_K = 0.90` on unfloored `Da`) and endgame Hegemony close-out pivot in `vplan_eval.py` & `victory.py` (`elr <= 15d`, `es <= el + 5d`, `own_heg >= 27,500`, `PHASE != 2`).

## Latest Verification Matches (`2a5f101..8a00245` — 0 traps / 0 `rfail` / 0 `bstall` on `8a00245`)

- **`smug-ahc` (`8a00245`):** **WIN — Smugglers Hegemony `g=8,768` + Assassinated Corrino (`g=7,952`)** (`HEALTH OK`, `207,709/207,709` valid contracts, `0` traps/`rfail`/`bstall`, `0` Smugglers warnings, **`MSmugglingOperation` cast 4×**, `Arrakeen` `100% -> 63%`, clean `accelerate` close-out `g=8,190–8,768`).

- **`smug-ahc` (`2a5f101`):** **WIN — Smugglers Hegemony `g=7,294` + 2-wave solo `Carthag` kill (`99% -> 80% -> 0%`, Harkonnen eliminated `g=5,857`)** (`HEALTH OK`, `invalid=0`, `chainscan` `range` halved `40.3% -> 21.5%`, `17.4%` survivors chained onward, `0` Smugglers worm deaths, `5/5` rotation exits survived, `0` Smugglers warnings).
- **`smug-fev` (`2a5f101`):** Loss — Fremen Hegemony `g=8,255` (`HEALTH OK`, `Tabr` `100% -> 69%`, **`MSmugglingOperation` cast 3×** [up from 0 across 4 prior matches], `0` traps/`rfail`).

- **`smug-ahc` (`c76692b`):** **WIN — Smugglers Hegemony `g=8,252`** (`30,964` vs `26,703`, `+859/d` Solari / `55k` banked, `11/11` taxes, `30/33` `Pillage` `Success` with in-field `pchain` chaining, `Arrakeen` `100% -> 41%`, `0` Smugglers worm deaths, `35` structs; exposed `14` `MBUWHeadquarters` `bstall r=157` + late `UndergroundNetwork` + `MSmugglingOperation` Intel starvation -> all 3 fixed in `4ed7be3`).
- **`smug-fev` (`c76692b`):** Loss — Fremen Hegemony `g=6,095` (pre-`4ed7be3`; Smugglers reached `go` on `Tabr` `100% -> 73%`, `HEALTH OK`).
- **`smug-fev` (`4ed7be3`):** **WIN — Smugglers Hegemony `g=6,825` + Solo-Destroyed Ecaz `Foliage` (`100% -> 58% -> 9% -> 0%`, `g=6,511`)** (`HEALTH OK`, `invalid=0`, `bstall=0`, `Main_BlackMarketBranch` built `g=4,343`, `emit_top_want_save` active for `MSmugglingOperation`, `3` `kstrike` waves / `kabort=0`, `20` ops cast, `0` Smugglers warnings).

- **`hark-afv` (`df636f5`):** **WIN — Harkonnen Hegemony `g=6,752`** (`31,074` vs `25,324`, `9/9` taxes, `84/84` Oppressions, `0` negative Water ticks, `+546/d` Solari, `H_Hero_1` survived `0` deaths).
- **`hark-sce` (`62e0d1b`):** **WIN — Harkonnen Hegemony `g=8,570`** (`HEALTH OK`, `invalid=0`).
- **`hark-acs` (`f48608d`):** **WIN — Harkonnen Hegemony `g=7,167`** (`HEALTH OK`, `invalid=0`, `MartialEconomy` finished at `g=857.5`; exposed `14` `bstall r=157` on full-village `OFFICE` -> fixed in `7addc35`).
- **`hark-sce` (`7addc35`):** **WIN — Harkonnen Hegemony `g=7,503` + Assassinated Ecaz (`g=4,447`)** (`HEALTH OK`, `invalid=0`, `bstall=0`, `r=157: 0`, `121/121` Oppressions, `53/53` `wsafe`, `0` Harkonnen warnings).
- **`corrino-dom` (`62e0d1b`):** **WIN — Corrino Hegemony `g=8,252` + 1-wave solo `Arrakeen` kill (`100% -> 0%`, Atreides eliminated `g=7,395`)** (`kstrike=1`, `kabort=0`, `ring=841k`, `42/42` `wsafe`, `0` Corrino warnings).
- **`fremen-cev` (`62e0d1b`):** Loss — Corrino Economy `g=7,319` (`Fremen 27,343` Hegemony, `0` Fremen worm deaths, `43` `m=block` buys after Vernius assassination dumped `330` shares onto the market; `0` traps/`rfail`).

## Pending Live Verification

- **Fremen, Smugglers and Ecaz (offline only, `fremen-distraction-87`,
  `smuggler-rescue-88`, `village-traits-89`).** Compare Awaken the People
  `hops` and `attempt` against concurrent Liberate orders. For stranded
  extractions compare `U`, `n`, `far` and `attempt` to actual survivors.
  The archived casts at Haynih and Ya-mah omit alternate sites. The recent
  sample lacks Ecaz. Check overlapping sanctuaries and compare two active
  Investment Offices to one active and one pending. Watch for costly
  construction delays and check operation tick time after refusals.
- **House decisions (offline only, `atreides-ceasefire-84`, `corrino-producers-85`,
  `feyd-capacity-86`).** Compare `opcfb` and `opcast` during simultaneous base
  and village threats. Check whether Corrino still rewards working duplicate
  producers at Larha-like sites and saves Authority at support-only villages.
  Compare Harkonnen `opick bn` with Influence headroom and `ophold ag/agmax`
  when Feyd is active. The recent Harkonnen logs sampled had Cron without Feyd.
  These archives show the decisions separately and cannot establish the gain.
- **Main base queues and Vernius fuel (`main-queues-83`, offline only).**
  In `2013b335c7`, Vernius drew the Fusion Plant four times during Hall
  construction. Check `mdead why=busy` against `bres r=41`, work elsewhere
  and time to the next completed base building. Watch for idle parallel slots
  or village spending delaying that building. Vernius chose its doctrine at
  g1 in this archive. The pre-doctrine fuel changes come from code inspection.
  Check Fusion Plant priority at ten free cells and heavy upkeep picks below 15.
- **Vernius operation targeting (offline only, `vernius-targets-82`).**
  In `2013b335c7`, both Empirical Data casts logged six fighters. The old
  logs omit other candidates. Check `nf`, `regions` and `attempt` during
  simultaneous fights and battles crossing region borders. In `fa576ec479`
  the Carthag campaign entered phase two at g4685 and committed at g4720.
  Verify `why=basekill` after commitment and local contact. Watch for missed
  support on small assaults and distinguish independent field casts.
- **Coalition Defense Breaches (offline only, `campaign-breaches-81`).**
  In `2013b335c7` Harkonnen mustered against Corrino at g3990 while Vernius
  was also at war with Corrino and defending its own territory. The old
  operation rules allowed unrelated fronts to influence staffing and spending.
  The archive does not establish a missed attack. Compare `bcamp` targets with
  `opbuy`, `ophold`, `kitdrop` and `kitwait` after a base switch. Check for
  duplicate purchases and longer waits when Tessia meets the Landsraad
  requirement at level one. Verify that a near-dead target no longer prompts
  cancellation of a held operation to make room for Defense Breaches.
- **Village construction and Vernius network (offline only, `vernius-grid-80`).**
  In `2013b335c7`, Ash-wahad picked a Recruitment Office just after annexation.
  Neural Node attempts hit construction at g132 and g193 before the office
  finished at g251. In `fa576ec479` both Za-val and Qad-dalus had the same
  refusal. The logs cannot establish node eligibility at the original draw.
  Check village `bres` r41 across factions, parallel construction, `nodefirst`
  followed by `bdone`, and the effect on early fuel, Plascrete and recruitment.
  Also check war-only operation offers after elimination. In `2013b335c7`
  Vernius fell at g4578 but remained Atreides' sole listed war at g6340.
- **Vernius operations (offline only, `vernius-operations-79`).** In `b240f40b26`
  the level-two campaign had infantry, Guild 1, two free slots and 349 Intel at
  g5636–5646. The house loadout introduced in `3dc0fc6` filtered out Supply Drop
  before campaign scoring. In `2013b335c7` the Ixian Core was under attack when
  Vernius offered only Ambient Connection at g3638 and g4180. Both offers led
  to preparation with no intervening cast. Check `opbuy` → `ophold` → `sdrop`
  against infantry arrivals, kit delays and supply losses. Check that home alerts
  stop new Ambient purchases and that keeping a copy for later off-grid combat
  leaves room for defense. Guild level fell to zero during the attack, so Intel
  savings alone may leave EMP locked. No post-change match has been run.
- **Early border staging (offline only).** The early target selector previously let
  any shared border qualify the rival's distant interior villages. Check peaceful
  `ebully` picks against the actual exposed border and the `pdec` village. Watch
  for missed nearby raids after war starts. The shared main-base scan now advances
  before skipping a missing entry. The loop risk came from code review.
- **Border war selection (offline only).** The latest archive `20270101-113728-b0c46f99-468528ed5f`
  predates `80ae0d9`. All four `pdec act=war why=dmz` rows had `n=0 cap=0 s=null`
  alongside matching `rep piv=3` rows. Atreides saw `E=0` at 2220 and 2480. Corrino
  saw 181500 at 2660 and 24548 at 3240. Check that later DMZ declarations name a
  real village and lead to contests or occupation. Watch `wait why=afford`, ordinary
  DMZ truce refusals and missed openings against weakened rivals with few sightings.
- **Base attack routes and arrival times (offline only).** In `20270101-113728-b0c46f99-468528ed5f`,
  Harkonnen targeted Corrino 2108. At `g=6180`, `kroute` read 1,590,451 defense at the
  other base 22224 against 641,737 column power. The same zone appeared at 6215 and
  6250, and `rhop` showed troops heading for (832,883). At 6415 `kitend` reported
  `lost=11 peak=13 dhp=1`. The log cannot establish whether a safer detour existed.
  Check `kroute nb/nw`, actual `rhop` waypoints and worm holds against `approach`,
  `onring` and late skips. Timing now follows the accepted route and each unit's speed.
  Watch for stacks split by the extra worm-active option or by different supply limits.
- **Main-base operations (offline only).** In `20270101-113728-b0c46f99-468528ed5f`,
  Fremen committed at Tabr at `g=5482`. At `5510` they held four operations with
  seven slots and none preparing. At `5535`, `opbuy` dropped Hiding Tracks
  (100 Intel before discounts) with 171 Intel and a 150 Intel campaign reserve.
  It appeared in `started` at `5632`. Tabr fell at `5645`. Check `opbuy home=true`
  against `ophold`, `opcell` and `opcast why=basedef` for earlier use and watch for
  slower campaign preparation. In `20270101-111854-6f9a1ca1-f9995f972c`, Carthag's
  defensive casts at `6382` and `6412` reported `lr=0` because logging truncated
  fractional life. Use the new `hp` percentage and check regional troop counts.
- **Campaign recruit routes (offline only).** In `20270101-012216-4a75df94-bf64c4cd02`,
  35 `rpoint why=camp` rows named an Airfield, including Harkonnen's 132692 at
  `g=6700`. These rows record selections only. Check actual arrivals when a forward
  airfield loses power or the recruiting base cannot launch. Watch for recruits
  crossing deep desert or missing a usable second airfield.
- **Capture races and recruit destinations (offline only).** In
  `20270101-012216-4a75df94-bf64c4cd02`, Harkonnen had 11 seconds left at Grimha
  at `g=3886` and Corrino committed at Fanah with 81 seconds left at `g=6504`.
  Old rows omit mobile power. Check `rally act=race mobile` against actual arrivals,
  especially with shuttle access or nearby guns. Fremen sent recruits to the
  saved point at Ubval at `g=5331`. Its old `rpoint h=0 fc=0` skipped the check.
  Watch for unsafe destinations and needless returns home during winnable fights.
- **CHOAM defense (offline only).** In `20270101-002105-c2b214f8-7b0052f248`, 126
  settled one-share blocks had `free=0` and `ceil=2500`. At `g=4173` the Smugglers
  bought one with 53 open while Corrino held 491 of 1122 and its forecast was 29 days.
  Check whether defenders preserve operating cash during unfunded threats and still
  contest sudden price drops. Inspect `choam` and `chbuy` together, including one-share
  live denials. Whether the extra liquidity helps stop a purchase like Corrino's
  final 107-share win remains unverified.
- **Siege reinforcements and shuttle pickups (offline only).** The fieldable pool could
  admit an army on the supply cost to a departure airfield after both target checks
  failed. The shared target check now accounts for airlifts without that override.
  Check `join`, `sweak`, `wfail` and actual arrivals for cross-base attacks. Watch for
  missed attacks when the supply estimate overprices the final walk.
  In `20261231-174830-9176b4ca-0ffb36ff4f`, Harkonnen 53073 and Corrino 146689
  logged `shhold r=AirfieldRange` around `g=6818` and `6862`. Those rows establish
  range refusals only. Check `shhold` and `shdrop` against pickup movement and boarding.
  Watch for early fallback if speed changes or a mobile airfield moves during a retry.

- **Defensive rallies (offline only).** In `20261231-174830-9176b4ca-0ffb36ff4f`,
  Fremen rallied for Yadak at Tabr with `n=0` at `g=7498, 7508, 7520, 7532`.
  The old rows cannot distinguish existing trips from failed dispatches. Check
  `rally.kept` and `rally.blocked` alongside `claimx`, `dstop` and `order`. Blocked
  attempts should let previous claims expire. Watch for units leaving the edge
  of the gather point one at a time, or failing to defend that point itself.
  After `off`, check that a distant threat gets a fresh timeout while repeated
  threats in the same area still share one. Check long walks after Patrol refusal
  for unsafe crossings and excessive holds when safe routes are scarce.

- **Harkonnen army recovery (offline only).** In `20261231-174830-9176b4ca-0ffb36ff4f`,
  Harkonnen picked Offices of Order at Ars-tah and Fon-dud around `g=5861` and
  `g=6233`. Nearby `econ` samples showed 35 and 13 Manpower with 24 and 22 free
  CP respectively. Each Office added 6 daily upkeep. By `g=7223–7436`, repeated
  `buyx` failures showed 41 free CP despite 2,800+ Solari. New Offices now respect
  the rebuild reserve. A depleted army can also earn the recruitment bonus past
  three Recruitment Offices to help cover existing upkeep. Check `bpick` and `bdone`
  against `econ` for recovering Manpower and shrinking free CP after losses. Watch
  for delayed Spice production or excess recruitment upkeep after recovery.

- **Deadline for stopping a Hegemony win (offline only).** In the Dec 31 four-AI archive
  `20261231-174830-9176b4ca-0ffb36ff4f`, Smugglers won at `g=7546`. Fremen still
  mustered 16 units at `g=7490` with `kl=9` days to first strike and `elr=1` day left.
  Corrino had an existing siege of Alifbu when the leader changed, then selected neutral
  Yatar as a step toward Tuek. At `g=7535` its `footsg` still showed no troops there.
  The crisis override from `d60bdf8` could keep an unlaunched attack past its arrival
  deadline. It now waives only the safety margin. Village denial also skips new detours
  when the two occupations alone would miss the public forecast. In `mod4-hsfc`, check
  `vdec`/`vplan res=arrival` against `bcamp` departures and actual leader village losses.
  Watch for idle troops or missed base kills if the public forecast proves too early.

- **Consecutive village objectives (offline only).** In the Dec 31 `smug-ahc` log,
  Smugglers finished Aish-ur at `g=282.8`. Army 4079 was 11 units from the village
  and joined the next Annex at `g=400.0` from 285 units outside Shasan. Later,
  armies 4012 and 4079 finished Eshlon at `g=603`. By `g=655` army 4079 was
  near Shasan with a priority-30 claim. The old one-shot scan could run while
  the old order's capture claim was still live. The new handoff releases only
  that order's claim, retries local objectives and lets compact survivors skip
  the home rally. Use `chainscan` to explain missed opportunities. Join
  `chain.oid` to `chainnext.prev` by faction and the new `chainnext.oid` to
  `end` to measure results per army. Watch for Waiting supply failures, stalled liberations and losses
  on low supply. No gameplay improvement has been measured yet.

- **Operation reserves and Smugglers retreats (offline only).** The Dec 31 `smug-fev`
  loss and win first showed Extraction Network held at `g=2388` and `5200` respectively.
  Neither logged a cast. The loss shows a Renegade Base and a different village as the
  operation center at `g=3652` (Scavenger Team). This confirms the geometry can differ.
  It does not establish a missed rescue. Check `opcast U`, `exn`, accepted moves, survivors
  and any lost siege progress. Watch `strand` after expiry or rejection and for missed
  evacuations beyond the nearby group. Check `opbuy` when Harkonnen has Sleeper Agents
  ready and Decoy Thumper offered. Verify Combat Drugs and Supply Drop can still be bought
  after higher-priority reserves. The two Smugglers logs cannot exercise that overlap.

- **Contest response (offline checks only, matches #184 and #187 reviewed).** In #184
  Ecaz occupied Grim-wan from `g=6759` to `6804`. At `6770` Ecaz had 28,456 Hegemony
  and the capture was worth 1,800. The replay log does not establish Harkonnen vision
  or a viable interception there. In #187 Harkonnen faced simultaneous threats at
  Harram, Griyah and Rabtar around `g=7760`. Keep active defenses and supply checks intact.
  - Check `hunt act=start decisive=true` against visible occupations, free responders and
    arrival times. During the cooldown (`gap=true`), check for duplicate orders at the
    same village. Watch split target groups for pursuit away from the village and
    premature `gone` or `won` cancellations.

- **Harkonnen Manpower (offline checks only, matches #184 and #187 reviewed).** The second
  Recruitment Office finished at `g=721` in #184 and `2430` in #187. In #187 a manual
  Oppression at `2022` spent 20 of 40 Manpower between two snapshots with 6 free CP.
  Check `oppgate` floors against `cpf`, `oppress` successes and time to refill after losses.
  Track Recruitment Office and Recruit Center completions, first Refinery timing,
  Solari and Water. Check that Offices of Order build one at a time and leave room
  for reinforcement income. Watch for missed profitable casts with Cron or Feyd.

- **Village assaults (offline checks only, matches #184 and #187 reviewed).** In #187
  Harkonnen launched at Arnram at `g=7760` and `8020`. Annex started at `7890`, `8110`
  and `8145`, with Atreides still owning the village. At `7905` the first occupation and
  siege were gone while the 180 s departure window was still open. In #184 the force at
  Sin-Al'nit went from ready to short as threat rose from 96k to 306k over five seconds
  (`g=6735–6740`). Keep checking reinforcement strength after launch.
  - Check `footlost` against `footsg`, fresh `footgo` and ownership changes. Watch for
    repeated failed Annex starts and for lost opportunities if the regroup delays a retry.
    Compare `footcap`, `mskip`, `pack` and `stay` for nearby armies leaving home versus
    committed troops continuing a siege.
- **Harkonnen follow-up on `b9209e1`:**
  - Run a full 35m Harkonnen sweep (`hark-sce`, `hark-afv`, `hark-acs`) on `b9209e1` to measure the combined impact of `725f18d` (econ/Maint/tdem) + `b9209e1` (urgent `ph=0 -> 1` muster), and investigate why Harkonnen still trails slightly in late-game Hegemony / Phase-0 mobilization against Insane AI (`#187` `25,962` at `g=8,160`).
- **Corrino Political victory & non-core follow-up:**
  - Re-verify `corrino-gov` Political completion (note `mod.cmd match` stopped on `win Hegemony blk=1` before Political resolved) and watch `buy Invalid` bucket noise (`101–227`) + base-kill final-30% conversion.
- **Espionage & agent transfers (Steps 91–94, offline-checked only):**
  - **Step 94 (`opbuy`):** Restored offers (Atreides Cease Fire, Corrino EMP Bomb) appear once; optional cells preserve the 500-Intel launch reserve.
  - **Step 93 (Assassins):** Early training leaves Intel for unpaid cells + launch; last-cell defense diversion dispatches an available replacement below the `0.75` factor threshold.
  - **Step 92 (Rival postings / `asnskip`):** Pre-launch cell progress is credited in `asnskip`/`opatg`; multi-rival staffing does not stall Counter-Intel.
  - **Step 91 (`agmove dst`, Oppression storm legality, councilors):** Confirm Guild stops at its 1–2 agent target, Oppression skips storm-blocked villages, and Tessia/Piter/Cron+Feyd paths behave as intended.
- **Broader coverage & release gate:**
  - Verify all 4 wincons across non-core factions (Ecaz, Vernius, Fremen, Atreides, Smugglers) and multi-seed Domination/Hegemony (`revcompare.py`), followed by a human-vs-AI match.
