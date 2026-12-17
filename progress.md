# Current work

Behavior rules: [AI-POLICY.md](docs/AI-POLICY.md). Engine facts: [REVERSING.md](docs/REVERSING.md). Commands and
log rows: [TESTBED.md](docs/TESTBED.md). Done items are deleted, not annotated; git log holds the history.

## Status

- Pinned build 26892463. A match runs only through Steam; close the game before `testbed`/`install`.
- No behavior switches (user, 2026-12-16): a change is the behavior, a live match judges it, git reverts it. Only
  `VANILLA_FACTIONS` stays as config.
- 2026-12-17 overnight: 22 test matches, every one with our AI clean (no exceptions, no error findings); bcheck and
  the full suite pass on both boots. Steps 1-3 and 5-9 of the strategic plan are built; most live checks below are
  the unseen fixes of batches 15-16, the four late fixes (d5ed795, 21b97dc, d66c4f3, 0063014) and the audit commits
  after 63fc63b (retreat ownership ends at arrival, rejected attacks and target changes respected, early/interrupted
  diplomacy guarded, adviser updates isolated).
- Weakest part: armies. No AI has killed an enemy base in any match; sieges of enemy-held villages mostly fail
  (Liberate 14%, Annex 25%, Pillage 36% vs 70-90% on neutral villages). Revcompare (single pairs, direction only):
  20-58% fewer armies lost since batch 10-14; capture tempo flat (+2-3 an hour).
- Unknown: play against a human; the release gate (several seeds per revision) has not run.
- `testbed off` restores empty macro slots (warning) because no clean `prefs` snapshot exists; the user re-enters their
  own macros (`mod.clean_macros`).

## Next, in order

1. Leader containment fails (killplan `112322`, main 4a8d589; stop on win works: `end: win Hegemony Atreides g3601`,
   closed after 9.2 min; not hooked: campaign `Objective.onStepEnd` wins). Leader named g850 (was g1960), yet Atreides
   won at g3601 (`105315`: g3130). `vheg` 21.4k at g990, flat to ~g1480, 24.4k g2210, 30k g3601. `vplan` flips:
   Harkonnen accelerate g890 -> intervene g1030 -> accelerate rl choam el 103 g1560 (while the leader stalled) -> heg
   g1700 -> intervene g1760 -> accelerate g1960 -> intervene g2160; lead Atreides g860, Fremen g1760, Atreides g2130.
   All factions start at war, so containment means keeping the war and the target. Two peace gifts to the leader
   ended it: g1740 the leader flipped to Fremen on a one-tax-step window rate (eta 39 d vs 101 d, Fremen 2k behind
   and flat until g2150) and Atreides' coalition pact got peace from Smugglers until g2130; g1560 Harkonnen read es
   108 vs el 103 -> accelerate -> peace to the leader g1638. `dwar` r 16 = MissingResources (war chest), r 28 =
   PeaceGracePeriod after a Diplomatic Congresses resolution won by Harkonnen g3001. Fixed (aa81306, 5ce9cc5, unseen):
   a sitting leader >= LATE_HEG within LEAD_HEG x LEAD_KEEP of the top stays leader whatever the ETAs say; the heg
   route forcing uses the same band and yields to another route's real finish within ETA_Q; `SELF_RACE` 1.0
   (accelerate only at es <= el). Live: `bkill act leader` Atreides ~g900 and no other faction named while it holds;
   no `peace accept why coalition` from Atreides; `vplan` intervene / disrupt `rl heg`; no `dstat` War->Peace between
   Atreides and a plan faction before g2000. The `bkr` window rate read the opening's jumps (el 32 vs real 86 at
   g1030) and stepped when its baseline rotated: hegemony finish now continues taxes as a rate of 1000 / 25 per day
   past the next three and the window rate is gone (caf21e9; replay over 16 archives: MAE 0.25-0.33 at 17-25k vs
   0.55-1.28; live: `vheg` fin < 999 and smooth, `bthreat` d with no 30-day jumps); open: the capture scan counts
   captures that never happen (25-30k error); unit deaths cancel a column before Action; Atreides' forced truce restarts a 10-day grace.
2. Killplan `134810` (merge-batch d3955c2, whole strategy batch; checks: bcheck 0, suite 9 test-side failures fixed
   since): `end: win Hegemony Atreides g3973 blk1` (132825: g3002), no `trap`. Best campaign so far: all three members
   went muster at g2860-2875 and go at g2985-3000 (bkreach phases {0: 12, 1: 2, 2: 12-16}, Pm/Da mean 1.09-1.30, max
   2.2-3.7, gate 0.39-0.44 of P vs 0.68-0.71), and stayed in go to the end; Arrakeen life 99 -> 75 (g3360) -> 48
   (g3950), never killed. Harkonnen / Smugglers footholds still `why 4 all unaffordable` (22-25 rows). Leader villages:
   Fremen `refuse ready` 28 / `weak` 14 (median 0.44), one Liberate Birnin cancelled after 11 g; Smugglers Liberate
   Aldalus g3360 ran 370 g. Next read: why ~1000 g of go took only half the base (strike, losses, refill).
   Before: `132825` (main a4a0649, pushed: + strike re-arm, leader-village captures; not 1ecb7bb):
   `end: win Hegemony Atreides g3002`, green, no `trap`. Failure: the coalition never passed muster. Phases {0: 27,
   1: 4} per member (only Harkonnen mustered, g2700), no go, no `kstrike`; bkreach Pm/Da mean 0.32-0.38 (max 1.43) vs
   BC_POT 1.65, `gate` 0.68-0.71 of P (120610 again; 125641 had Pm/Da 1.13-1.19), drops cast 1 / 0 / 0; raids on the
   leader's villages `refuse weak` 42 (median 0.39 of the bar) while Atreides went 2.4k (g310) -> 27.4k (g2400).
   Cause (agent, no behavior change): Atreides' Da was 0.81M (125641: 0.55M), so entry needed 0.74-0.81 of all member
   power through the gate; the gate admitted 0.13-0.17. Harkonnen / Smugglers stage 800-1200 from Arrakeen, the walk
   costs 290-420 supply against max 65-440, and a Drop credit can't cover it. Their footholds fail on the Annex cost
   (`footx` why 4, every candidate unaffordable, 84 of 87 rows; Authority goes to neutral Annexes first). Fremen's
   leader-village `refuse weak` / `ready` were correct (0.62 of the bar, median). leaderpress named Fremen (most-raided
   owner): fixed, it reads `bkill act leader`. Added `pmx` `gfar` (gate-refused even at full supply), bkreach `need` /
   `gfar` / `footx`. Live: if `gate` is mostly `gfar` the walk is unaffordable (footholds help); if small, counting
   refillable armies in Pm is the candidate. Denial reading merged (unseen): a captured leader village cuts its
   Hegemony total once by one village (600 medium map, +1000 special region; `ControlledRegions` is NoStock, a level,
   not a rate, about 15 days of tax); Pillage unverified. Footholds are not vanilla Annex candidates, so muster posts
   `bcden` / `bcdnk` when the foothold pick is cost-bound (`footx` why 4) or running and the saving fits half the time
   to the leader's finish; then scoring drops dear neutral Annexes beyond `BUNKER_R` (`bkden`), leader villages score
   x1.6 and are held while nearly affordable, the Drop's reach and lock go to leader / foothold orders only. Nothing in
   muster / go / strike reads it. Live: `bkden` rows, `footx` why 4 -> `footcap`, `au` climbing, `sdrop lock` targets;
   failure = `bkden` with no `footcap` for long. Open: DEN_* untuned; `sdrop-trip` lock has no denial filter.
   Before: `125641` (main 1b0fb5b; every fix through the joint press): `end: win Hegemony Atreides g4501`,
   12.8 min (120610: g3615, 122247: g3398); bcheck / opzone / suite green, no `trap`. Seen: the drop credit (Pm/Da
   mean 1.13-1.19, was 0.27; drops cast 3 / 2 / 2 why basekill), phases up to 3, `footx` why 3 / 4 / 5, `kstrike why
   bar` g3420 (Fremen ring 307k = 0.76 M), CHOAM `chbuy` only Harkonnen / Smugglers, lim held 130, no `rl choam`,
   `wride` 3, `uhqp` pay <= 48 with no leak (no lead pay: no leader village in reach). Unseen: `raid refuse why sync`
   (0 of 15 raid starts), a Diplomatic Congresses ballot (no vote). Failure: one strike in the whole match: base hp
   100 -> 66 g3420-g3920, then 65 flat to the end while phase 3 held to g4345 and fell to 1 / 0; Atreides 27.8k g3310
   -> 30k g4501. `skip busy` 134 (122247: 129), not down. Atreides forced peace on Smugglers at g4190 (`pdec` force;
   Smugglers `nowar` until war g4500, the 10-day grace). Members' Liberates on the leader's villages: Fremen 5886
   army-g, Smugglers 2335 (Marnit 778 g, then Cancel ph 4 by the engine).
   Strike stall cause: the strike marker held the go to g4225 with no second ring; single healed wave armies walked in
   and were pulled back by micro Flee / vanilla fights (2717 every 5-10 g); damage is permanent (base regen only in the
   SpacingGuildRessources window). Fix (e2bf2ef, unseen): `bcamp kspent` re-arms the go after BC_KS_STALL without base
   damage (phase 2 -> 2, new go time, ring, next strike on its own bar). Live: `kspent`, a second `kstrike` with hp
   kept, no go held ~900 g by 1-3 walkers. `skip busy` = foreign orders (Harkonnen vanilla Annex siege prio 3, Fremen
   Resupply trips, Smugglers worm escapes), not a leak. Follow-ups (1ecb7bb, unseen): the ring mass share is
   BC_KS_RING_M x sqrt(remaining life) (REVERSING base-kill arithmetic, a one-wave N^2 fit); `_ready_gate` holds an army
   on an accepted micro Flee Move until it arrives (`micro.flee_owned`); bkcamp builds `ndland` once. Live: no army
   alternating Flee and ArmySiege, a lower `ring` bar on a second `kstrike` at hp < 100. Open: `rot back` releases at
   ROT_BACK wherever the army stands; numbers.py M can still count a fleeing army.
   Leader-village captures vs the base (b5bc2df, be88d5c, unseen; user: take the leader's territory when the base is
   out of reach or too strong, never at the base attack's cost): past attrition a member of a live campaign keeps every
   army its arrival gate admits; `strat._launch_ready` lets only gate-refused armies take a leader village; the keep
   drops a walking press holding an admitted army (`strat drop why camp`); an occupation under way finishes; phase 0
   unchanged. 125641: the stack stood 93-98% within 300 of Arrakeen in every phase; H is position-aware (FC_REACT_T),
   so villages 70-326 out are weak and the far ones (Marnit 579, Run-riyah 609, Qal-ur 648) fail on supply reach;
   gate-refused power at muster 0.19-0.9M. Village hegemony is a per-zone level (`Zone.getHegemonyProduction` x
   ControlledRegions 600, special +1000): Liberate / Annex cut it, Pillage unverified. Live: leader-village `raid start`
   in phases 1-3 only by gate-refused armies, `strat drop why camp` only at a phase change, `pmx` busy down. Open: the `intervene` decision does not read campaign reach; Harkonnen's vanilla Defense / Resupply orders
   hold armies; Supply Drops for Harkonnen / Smugglers raids; nothing pins the leader's stack; CHOAM: humans below 10%
   are invisible as buyers, CH_RIVAL_MIN / CH_BLOCK_PX untuned, no `m block` seen. Tools: `tools/bkreach.py`,
   `tools/leaderpress.py`, `tools/uhqsum.py`, `tools/noslotscan.py` (heal noslot is not a regression: allied sietches
   with no slot on the army's side, PENALTY only).
   Audit batch (merge-batch, unseen). Live checks: victory.py unknown own finish no longer races (9998414): no
   `vplan` accelerate with el = es >= 999. strat.py `slow` spares a press with a live Military order (aa0bf1f): no
   `strat drop why slow` while it stands. micro.py Flee Move owner (53e694e): no alternating `dact` Move points per
   army, `fskip` rows. econ.py bres stall per village and kind (61e0eed): `bstall` for main-base kinds. build.py
   spice-first demolition (2e30241): `sdem`, then a Refinery `bpick` there. world.py defend hysteresis scales the
   commit bar (3ea4680): `dhope` M/H <= 0.84 within 90 s of a `rally` commit. council.py Diplomatic Congresses
   (2e954bf, `Faction_ForceTruce` = winner at peace with all): `cnact` vote r DiplomaticCongresses, no bk war ended by that
   resolution.
   Tests: choice-pinning asserts replaced by invariants (b731a4b, 72ae74e), rule sharpened in README (e29027b).
   Later in the batch: safe_heal trap since 5e4d51a (the army heal key passed the Army as `this` of
   `AIOrders.findPositions`; now the owner's `aiController.aiOrders`, skipped for a human; 9aabcf2): no `trap`
   destinations.safe_heal, `heal` `noslot` rows appear. Annex focus not judged by a scan whose list has no enemy
   village (vanilla `allowEnemy` shut; 963f86c): no `afocus` drop gone / set score pair at `ascore` n <= 2. Hunt start
   judges forecast and turret cover at the group core like the abort (ee246d8, b381ace): fewer start-then-abort `weak`
   / `turret` within seconds, `nogo turret` instead. Raid `weak` abort rows log H = forecast, M = ABORT (e8bf201);
   stage on-centre fallback scratch register (8be88ef). Open: 3 `retreat.build_retreat` `.pathGrid` traps (112322,
   g2741-2802); the vanilla path that cancels a fresh Annex `stop src <none>` with no `tcan` (Harkonnen Hal-Al'fir
   g1961.8, `105315`); `aswt` / `ascout` / `acmin` keyed on the same alternating scan list.
   spos: the target's militia (`siege.activeMilitia`) counts as contact (117024f; `_army_loop` skips militia, so spos
   stepped armies out of the militia fight every SPOS_T and micro's ArmyFight walked them back: 125 of 332 same-P
   re-sends stood still in 8 logs): no spos `dact` Move to the same P within 8 g of a militia ArmyFight on the army.
   spos owns a siege army's position once it stepped out of a gun's reach (aa430c6: micro's siegers Reposition to the
   nearest point of the village, inside the guns, and its ArmyFight on the covering MissileBattery undid every spos
   step within 4 g; 23 logs: 4287 spos Moves, 1240 micro Moves and 719 battery fights within 20 g of one). spos stamps
   `spt` / `spg` on an accepted step and refreshes it while the order lives; `micro.spos_owned` skips Reposition and
   structure attacks other than the target (SPOS_OWN_T 20 g); army fights and ArmySiege stay micro's. Live: after a
   spos step no micro Move / battery ArmyFight on that army, the army within ~20 of P, `ohold` rows. Open: fights on
   armies > 60 away (533), the Flee site. Log rows: `t` = real seconds, `g` = game seconds; time with `g`. `cnact` obj of the Diplomatic
   Congresses ballot is now `diplomatic_congresses` (4f526e4, wording only).
   bkcamp muster exit = the go bar on the same reach max(Pm, M) (d06315d; was Pm < 1.3 Da under a 1.5 Da go bar, a
   dead band where a muster could neither go nor leave; `050843`'s 1100 s muster predates d5ed795 / 75b39db /
   cfaf60f): `phase` rows log Da; 1->0 only with max(Pm, M) < 1.5 Da after BC_COMMIT, no 0->1->0 within ~600 g.
   bkcamp M from the go on counts what the dispatch can send (a622e76; a campaign-held army counts as it is, others
   pass the dispatch's refill / free tests; 112322 had 150 Smugglers / 111 Harkonnen `skip refill` rows while M read
   1.6-1.8M vs ring + arr 0.25-0.75M): `gather` / `kstrike` M near ring + arr + sup, `kstrike why bar` before the
   plateau. BC_STALE reset logs `phase why stale` (e5c8391). Raid launch vs walk-plan supply (828d7fd): a free Supply
   Drop is credited only where `sdrop-trip` lifts the engine's read (`_vreach`, duplicates sdrop.py 545-558), and an
   army beyond `AI_Army_MaxDistNoRally` 150 with no ride is priced at the target's land distance (vanilla rallies on
   our land): fewer `raid start` -> `wfail` InsufficientSupply (Fremen / Smugglers Pillages). Open: worm rides refused
   InvalidThumperSlots 57 of 139 in 8 logs: the engine plans a ride only when a cost-400 flood from the target's
   landing reaches sand of our own zones (REVERSING "Worm ride thumper slots"); `common._ride_reach` asks the
   engine's own `findNearest`, the plan walks with `wplan why reach` and `_ride_leg` (raidsup / vsup) credits no ride
   for a refused target (091fd2a, cd4dd44, unseen; live: fewer `wstall plan InvalidThumperSlots` and Fremen
   InsufficientSupply deaths, no `trap` from `_ride_reach`; open: slot packing for many armies); the `muster n` re-send in 050843 is the first wave back from vanilla Resupply trips after backing a
   partner foothold off our land (DR_HOLD_SUP 0.15 floor there; source of the Resupply orders unproven; check
   `selfsup` / `stay` near the foothold).
3. Strategy specs (user, `docs/STRATEGY-FEEDBACK.md`, `docs/STRATEGY-EVIDENCE.md`; built items trimmed there).
   Merged, unseen live: `tools/matchoutcome.py` (win / milestone / censored per session, cut row, flags per revision),
   `launch` record bound by `mod log`, `bench-enabled` + `--focal` + per-run `outcome`, stop line `blk0/1`;
   `tools/strategypairs.py` pair histories; victory.py `mode=asm` until the campaign leaves attrition and the engine's
   village / tax value (`AllFactions` pays 800); coalition partner = publicly at war with our leader, Diplomatic
   Congresses counts only votes on its choice (`cnact` `ch sk ag fl`), scenarios `pivot4(-b)`; CHOAM `min(5, open)`
   lot, `can5`, `chtx` rows and `choam` deltas, scenarios `choamcouncil(-nomil)`; research route key per faction,
   `rdev` start / done, `bstart`, `snap kn`. Live checks: `bench.py new X --tier enabled --focal` one-seed pilot
   (launch block, `LAUNCH DIFFERS`, `win`); `pivot4` / `pivot4-b` (`cnact`, `pdec` st 2 only at war with the leader);
   `choamcouncil` (`chtx` src, `dk`); a Harkonnen campaign match (`rdev` dur vs done gap); killplan `vplan mode=asm`
   in ph 0. `tools/strategyreview.py` race / episodes / turning points + logfeedback `strategy` section (merged);
   wired to matchoutcome (`win` / `milestone` / `censored`, cut row, censor reason, flags, AI-off spans end windows),
   `sections.pairs` on the same cut rows with the forced-peace chain merged, cache key `ANALYZER_VERSION =
   2.p<pairs>.m<outcome>` (bump it on any change to what the review returns), `mod log` passes `source_sha256` and
   `launch`. Checked on 120610 / 122247 / 125641 / 132825 (cut lines equal matchoutcome; g3370 / g4190 forced peaces
   named). Open: live AI-off span > 60 s; a truce turning point on a real match; cache ignores a changed launch sidecar.
   Assassination evidence merged, unseen live: rows `opatg` `opatk` `opag` `opinv` `opcsf`, `opsurv` per attacker,
   `opcell` `fb` / `sol`, `opvan` `cf` / `cn`, `opbuy` quote; Cell Search wrapper drops villages whose cell was already
   found (103134: Harkonnen searched 864 twice). Check: `mod testbed on --scenario assassim`, rows above, no repeat
   `opvan` on a village after `cf` 1 while others exist, no `trap`. Built, unseen live: the held op is cancelled for a Cell Search only while Solari covers the engine quote (`opsurv` `cq`; no `opcell why det` with `sol` < `cq`), and base-kill kit preparation (Landsraad 2 agents, Defense Breaches / Burden purchase) goes to the first faction publicly at war with the leader (`opsbrain/designate.py`; rows `bklandx why notme`), with no partner plan level, agents or held ops read in `opsbrain/`. Open: planner reads no campaign reach (needs a
   bkcamp reach map); construction completion needs an entry patch of virtual `onFinishConstruction`.
   Diplomacy (user, `docs/AUTONOMOUS-DIPLOMACY.md`). Merged, unseen live: public-only partner forecasts (bkill truce
   offers, council pursue/hold reserve = open opposition, deny ballot, `ppt` pact record read public wars only, never
   another faction's `bkv` / `vtgt` / `cnobj`); peace gate passes a pure Guarantee of Safety and any offer during a siege
   on our structure (`pbs`) to vanilla; `nt` counts a pact once; apparent allies that voted elsewhere -> `cncd`, `cnact`
   `ab ak df`. Check live (pivot4 / pivot4-b): those rows, `rsv`. The `sd 99 soon` flag was a stale build (guard since
   0ef758e). Open: partner `bkv` reads in `bkcamp/numbers.py`, `bkcamp/member.py`, `common._bk_partner` (annex / dmz / hunt / retreat / muster callers); per-council
   assessment row; Guarantee engine direction. Trade observation merged, unseen live: `Invalid` = sender lacks the
   treaty unlock (code + logs; all 13 are agreements, no other send is Invalid); `dchk` row after each treaty send;
   `tools/tradeledger.py` replays 456 sends / 34 agreements / 12 TradeMaxItems / 13 Invalid / 9 settled. Engine adds
   ImproveRelations to an agreement when the pair has no pact (unobserved). Check: a match with agreements, `dchk`
   `uks` lacks the treaty bit when `r` 2; `tradeledger <log> --attempts` -> `treaty_not_unlocked`. Adviser v3 request
   transport merged, unrun: `goalspec` v3 `op request` + `CAPABILITIES`, `goalfeed` one-shot publisher, game admission and
   `gcap` / `greq` rows, `request_take` / `request_report` for owners, `probe` kind, sidecar request book / menu /
   digest. Check live: `gcap` (`rq` 4, `v` 3), then `mod.cmd goal request FACTION --match TOKEN --observed G --expires
   G+300` -> `gack` accepted, `greq attempt` + `settled` (`owner hook`); same rid -> `duplicate`; `proposeTrade` ->
   `rejected unsupported`. Next: trade and council owners register `proposeTrade` / `allocateBallot`. Any new
   declaration writer must call `aimod_rpban`. Spice-shortfall
   trading merged, never run: `rules/trade.py` (need = tax cost - stock - projected harvest within 270 s of the tax;
   partner with Spice above its own tax, not at war, not the leader; give with the lowest opportunity cost; one executor
   `aimod_texec` that refuses locked treaties and checks tradable resources and item slots after construction; incoming
   mod-faction valuation between the peace gate and vanilla). Rows `tneed tcand tdec tsend tsettle tpay tin`. Check:
   `spiceshort` (Harkonnen buys the gap, `tsend` r 1, `tpay` ok), `spicenone` (`tdec nopartner`, no offer). Open:
   `getCurrentContractCost` = the paid amount; whether a partner's Spice and tax are visible to a rival; TR_* untuned;
   adviser `proposeTrade` executor (call `helpers['texec']`); vanilla initiation still runs. goals.py build crash
   fixed: a later `from rules.common import *` re-exported `thresholds.ACTION` (5) over goalspec's `ACTION` (now
   `ACTION_KEYS`). Running: Atreides rebel defense at Rabnah, base siege stall at 48% (134810), namecheck star-import
   shadowing check.
4. Read the `cost` block of the next fast8 (`redir.X - vanilla.X`, `hook.*`); then killplan for the go bar and the
   mass kit (base-kill items below), roleplay_adviser, govhold, diplocase.
5. A winnable campaign strike (see "Open: base kill"), then the step 4 release gate (`STRATEGIC-PLANS.md`).
6. Memory growth (see "Open: commands and ownership"), then a human-vs-AI match.

## Open: strategy and diplomacy (live checks)

- [ ] Step 1 observers (batch 4): `dbrk`, `dans` act cancel, `sw`/`rw` on `dsend`/`dans`, `sa`/`ph` on the `peace`
  held-siege refuse. Live: `sw`/`rw` on every offer row; a `dans refuse` with no `peace` row mostly sw < rw; `ph` 4/5
  on held-siege refusals.
- [ ] Step 2 exit check passed (4th `closerace` run `055108`: past the first tax, leader named at g1730, Atreides
  `disrupt` naming Harkonnen, `en` 1 on all 70 rows, Harkonnen Hegemony win g2251). `chbuy` rows `m stake` (48) are
  expected (income share bought for every AI whatever its route): amend TESTBED "Close race, no leader" to forbid only
  `chbuy` `m route|bid`, `cnobj`, `cnact`. Then close step 2.
- [ ] Step 3 exit check: `mod log --score` `diplomacy cases:` beside `plan consistency:` (all 0 tonight). Cases not
  reachable between AIs: an answer after a leader change, a receiver short at confirm (need a human party). Run
  `diplocase` (Influence cap 1200, Fremen 0) to reach `both sent`. Coded unchecked (batches 7-8): kept peace
  (`pbk` bought peace holds while the saved structure is ours; `ppt` offered pact holds while `vtgt` names its
  leader), plan hold (`pdec act wait why plan`, `pairs._plan_hold`, no ally/tribute exception), peace-partner targets
  (`army.build_defense_truce` / `build_peace_targets`, `dtru` src defense|defworm|action), `dstat` status row (every
  `dwar r 1` has one `dstat` before it; `unrouted war` 0). Live: `dtru` rows, a stalled Action order ends, no non-leader
  war under a level >= 1 plan. Open: `bcamp` rows have no target faction; a dmz war on a non-leader while our plan
  targets the leader.
- [ ] Order-war (`pairs.build_order_war`, e841bd8): 0 why `order` rows in two matches. Live: with a truce partner,
  `pdec` why order act war then `dwar r 1`, or blocked with no `dwar` and no stalled siege.
- [ ] `pdec` waits: producers read `dmz._stance_partner` (batch 15); a war refused r 74 UnitsInEnemyTerritory waits on
  `pairs._armies_hold` (`pdec` why `armies`, batch 16). Live: `pdec` wait why none st 2 with only war bits ~0; no
  repeated r 74 `blocked` while an army sits in the victim's zone. `reserve` can starve a dmz war when council spending
  drains Influence (watch). `buyx` "buy Invalid" is vanilla at the CP cap, not a defect.
- [ ] Known refusals: war asks go through `DiplomacyManager.checkDeclareWar` first; zone casts need the caster's
  `Zone.isDiscovered`. Live: `dmz`/`pguard`/`bkill` war rows with no PeaceGracePeriod or MissingResources;
  `opfail` ZoneNotDiscovered 0; if a war never fires after grace, EReason Success is not index 1.
- [ ] Reserve readers (batch 4): `aimod_pdec` holds a dmz / guard war while Influence - `getWarDeclaringCosts` <
  `cnres` (`pdec` why reserve); council pursue targets max(50, best rival charter + 1), `cnobj` `pursue/wait`;
  `_pannex_ok` needs PANNEX_INF + reserve. Live: TESTBED "Reserve readers live check".
- [ ] Council steering (`govlead`): deny ballots sized to the live margin are live (`044048`: deniers beat the leader at
  7 of 8 ballots by 5-13 votes). Open: a 5-vote margin is thin (minor houses, compile factors 1104/1105 can flip it);
  deniers on different candidates size alone; `rsv` per denier may over-reserve. Live (govlead `094555`: DuneGovernor denied 922-921, asks 350 / 340 / 160 with `nd` 2 / 1 / 0): the missing
  votes are split by Influence stock among uncommitted deniers (`cnact` `nd`); the last also covers uncommitted vanilla voters' votes left
  (`va`) when affordable (TESTBED deny-split check). Backing a second rival into the seat hands it a Governor clock (weigh that candidate's own finish). Run `govhold`
  (Harkonnen granted the seat: hold, deny, tenure win).
- [ ] Deny counters (batch 6): CHOAM leader limited by money -> `disrupt`; pool/cd -> `deny gap pool|cd`; gov `gap -`
  once `cnobj deny`; `cnobj dilute` votes `CHOAMDilution` yes (own share < 0.25, route not choam). Needs a CHOAM
  leader: scenarios `choamlead` (Smugglers 42%, 3000 Solari: others `disrupt lim money`) and `choamlead-cd` (40%,
  25000: `deny gap cd|pool`, no war); a buy past 50% ends the match (`mod match` exit 4, game time frozen). Live:
  Smugglers `vplan plan lead rl choam`, `chbuy` route then bid. Testbed blocks the Political victory (`cnest lim off`);
  `allowVictories` lifts it.
- [ ] CHOAM victory bid (batch 4): route choam and own `eta` < CH_BID_D 6 d latches a bid to > 50% (`chbid`, release at
  9 d); lots above the mode ceiling (stake 200 / route 450 / bid 1000, guesses) are not bought (`chbuy` why price).
  Evidence: Smugglers' 42.6% stalled at eta 38 d (`215326`), 91 shares at 417 (~60k Solari vs 8.5k). Late quotes reach
  ~8x opening, so a bid is affordable only on an early stake. Live: `chbuy` m bid then `bp1` > 5000; `LOTS ABOVE
  CEILING` absent.
- [ ] Trade funding (batch 5): dipobs `_leader_gate` refuses a deal giving the leader our response targets its route's
  resource (heg Spice + Influence, gov Influence, choam Solari) except against our own Spice tax shortage. Live:
  TESTBED "Trade funding check" (`dlead`, `leader funding:`; watch refused-send retries). Open: accelerate responses,
  Plascrete, deficit exception beyond Spice, Influence given below the council reserve (recheck in `govlead` with
  `rsv` > 0). Continuing agreements: none settles (12 proposals all refused Invalid); revisit when a `dtrt` row
  shows an agreement kind, then raise `treaty.stats.tradeValue` in data.
- [ ] Victory estimates (batch 4): bkill `bkdc`/`bkdg` read `chfin`/`cnfin`; `vplan` adds `sr`, `lim`. Live: `vplan` rl
  choam/gov with `sr` same, `lim` from the estimator, `gap` market|vote, lvl 0.
- [ ] Victory kill time (step 8, batch 4): `kr` = (life ratio + 0.75 per further main base) x 527 days + 11 d assembly;
  a whole base reads ~538 d, so fresh intervene is rejected (`rej kill`) and the response falls to disrupt/deny
  (honest estimate kept; campaign duty is the problem). A running campaign's own pace can only shorten it (`vkt0`,
  `vkl0`, `vkdy`). Live: `vplan` `kr` ~538 on a whole base, falling only on a campaign taking > 0.2% life a day.
  `VP_KILL_D`/`VP_KEEP`/`VP_DAMAGED` untuned. Expected order: disrupt ~20 game days, intervene (`kd` ~43), run, then
  a `bcamp` campaign; the leader's rate stays <= ~229/day (watch for another +4400 jump).
- [ ] Hegemony (step 6, batch 4): `victory.emit_heg_finish` feeds `bkdh`/`bkd` (passive production, payable spice
  taxes +1000 each every 25 d, up to 3 nearest neutral captures); row `vheg`. `vheg` scans neutral/enemy villages (enemy
  after 6 d, special region +1000), verdict per slot, `vhtx`; a score focus swaps to a counted village (`afocus drop
  why swap`, landing before `vhtx`); `_hold_open` measures shortfall against the last reading. Live: `vheg` td reaches 0
  at the tax times, `cn`/`sv` > 0 with a cheap neutral near base, `fin` vs `bthreat d`, `afocus` swap rows, `lt` <=
  `tx`, `gfx done`, `holdend` only after 300 s of flat `wait` qty. Rate is cached production only.
- [ ] Survival (step 6): `opsbrain/slots.py` `_slot_arbiter` answers release (`why end`), assassination response (`det`),
  campaign Supply Drop (`bkdrop`), one verified cancel each (`opcell`, `opcfail`); `det` only when Solari covers the search quote (`opsurv cq`); Cell Search scores 145 while
  wanted; row `opsurv`. Evidence: Harkonnen held a search 400+ s after 7 launches (~1400 Solari) in 20261004-2314.
- [ ] Roleplay (step 9): `forbidDeclaration` ran live twice, 0 violations; adviser A (runtime table `rptab`,
  `aimod_rpadv`) live, B (goals file v2 `rules`, `mod.cmd goal rules FACTION --ban VICTIM[:UNTIL]`) and C (`steer` op
  `rules`, scenario `roleplay_adviser`, scripted provider) built, unrun. Live (TESTBED "Adviser rules live check"):
  `gack` accepted x3 and rejected stale / rule, `rpon` src adv, `rpoff`, `rpblk` only while active; first ban lookup;
  a replacement's separate scorecard window; adviser sees real `dstat` changes for either party; no peace on a refused
  offer; in `vsvanilla`, updates to a vanilla actor get `gack` rejected. Then a real provider.
- [ ] Watch: `211441` froze once at g1560 (`hxd.WaitEvent.update` null access, vanilla thread race; two later clean).
  If it recurs trace `hxd.WaitEvent.waitUntil` via ailog.json; no guard in `update`.

## Open: base kill

Report damage at each wave end and before the next, time to reassemble and confirmed losses; record zero-damage waves
apart; where death or survival is unknown, report unknowns. `kitend.lost` counts missing wave presence.
`kitend` hp is the kit's, not the base's.

- [ ] Muster and go on reachable power (d5ed795 + phase.py go bar, unseen): killplan `050843` held the plan ~1200 s
  with no strike: entry/exit read `Pm` but the go read M (~0.55-0.7 of Pm), best M 848k vs bar 0.84-1.3M. The go now
  needs `max(Pm, M) >= BC_KILL x Da` and `M >= BC_GO_NEAR` (0.6) x Da standing in the circle. Sabotage and Breaches act
  on gun cover Dg and the base's life, not Da, so they are not credited before the go. Live (killplan): a hopeless
  muster releases its armies; `phase` 1->2 with `Pm` > M; then `kring`, `gather` ring/arr/need, `kstrike` or `kabort`.
  If arrivals fall short: log excluded power by reason (refill, busy, outside the circle) on the muster `state` row.
  Harkonnen's staging is unverified (no `muster` rows in 050843 because no army was free, not proven stagingless).
  Killplan `090152`: no go. The coalition targeted Fremen's Tabr; `Pm` 0-750k vs Da 0.3-1.17M from geometry, not a bug
  (nearest land: Smugglers 828, needs max supply >= 510 vs 260-300; Harkonnen 375, Atreides 246 arrive at 0.5 only near
  full supply); phase 1 once at g4075, then Fremen passed 30000 hegemony (~g4300, victories blocked in testbed) and
  `rej kill` was correct. Unseen (cfaf60f): P/Pm/M judge each army by its owner's controller orders (they read the
  reporter's own, so an ally's busy armies looked free: Smugglers Pm 302605 vs 609182 for the others at g3100); `bcamp`
  act `pmx` (60 s per faction) gives power left out of Pm as `busy` / `gate` / `life` / `nostg`. Live (killplan): `pm`
  equal across reporters at one time; `busy + gate + life + nostg` = `p - pm`. Unseen (0a19a77): no-drain ground counts
  as land (`shared._nodrain_zone` reads the army owner's `cacheData.alliedZones`): the staging pick and `_arrive_gate`'s
  off-land leg (`aimod_ndland`) share it, so a Smugglers UHQ zone stages and spares the drain but never refills
  (Smugglers.md). Live (killplan, Smugglers in the coalition): a `muster` staging on a UHQ structure 139-151 from Tabr;
  Smugglers `pmx` `nostg` / `gate` lower. The raze's column wait uses `_nodrain_zone` too (d8b870e); go.py's strike-point
  sampling stays owner-based (vanilla's rally needs owned cells). Live: `wfail` InvalidRallyPoint / Slots for a wave from a
  UHQ staging (then the strike point needs another anchor). Open: who grants attr 1320; fall back to the leader's villages when its base is out of reach for most of P.
- [ ] Commit gate: `shared._ready_gate` (on the ring point, not busy/dying/refill/held/claimed); at 300 s only a ring >=
  0.5 x the Da bar commits, else `kabort` and regroup (`bcsgu`). Live: `bcamp act skip` why per army, `gather` ring vs
  `sup`/`arr`, `kstrike` why, `kabort`; `wave` hp%/since, `direct` age/ns/nw. Check the 45-unit ready radius is not too
  strict.
- [ ] Denial while the base is out of reach (a183df7, unseen): killplan `090152` g2720-4300 had `intervene` with Pm under
  the entry bar, and 5-9 of the leader's 10 villages had no spare army within `BK_PRESS_R` 900 (only Smugglers pressed,
  ~10 times, every press dropped `weak` / `nolist`; Atreides `refuse ready`). The leader's villages now use
  `BK_ATT_PRESS_R` (4 x `PRESS_R`, 1800) while the bound base is in attrition (phase 0), `BK_PRESS_R` from muster on.
  Live (killplan): `bkpress` `rr` 1800 in phase 0 and 900 after `phase` 0->1, `reach` count down, `strat` press and
  `raid` starts on leader villages from several members, home villages held (`home` race gate). Joint press (ad53a48,
  unseen): plan members post their power at each leader village (`jpv` / `jpt`, rules/joint.py); the pick, keep, raid
  launch and the siege `sfc` gate add `JOINT_W` 0.5 x the others' fresh posts (allies pressing this village only once a
  press is on), and a village an ally presses ranks `JOINT_PREF` x nearer. Live: two or more members press one leader
  village within ~60 s, `strat` / `bkpress` `jp` > 0, fewer `weak` drops. Open: members picking different villages in the
  same pass window, `rw nolist`, Atreides `refuse ready`.
- [ ] Arrival supply (batch 14): `shared._arrive_gate` projects arrival supply (supply - 0.35 x the off-land leg); before
  dispatch an army must arrive with 0.5 of max, once marching only an arrival under 0.15 or life under 0.6 pulls it.
  Muster claim at refill floors (life 0.6, supply 0.5, `bkfree`); go clock from the base's latest member dispatch
  (`bcapt`); `kstrike` banned in the regen window; re-arm in place after a lost wave. Evidence: `022227` 80 `skip refill`
  pulled a dispatched wave out. Live: `skip refill` near 0 after dispatch, first `gather` ring + `arr` >= 0.5 x M, a
  `kstrike` within 150 s of dispatch, no `kabort` within 150 s of an `approach`. Open: a base kill needs mass, ~15-18
  armies at once (killplan `004150`: 9 armies with Breaches took 9.5k of 40k hp in 100 s, 16 hp per army-s, damage ~N^2;
  REVERSING "Measured wave"). The base heals only inside the SpacingGuildRessources window while not fighting.
- [ ] Mass kit (d8ef695): `ops-keep` also exempts a held MGearSabotage (Defense Sabotage) from the 15-day sweep
  (`004150` `ophold`: held ~430 s, then vanished, three times); `BC_KS_RING_M` 0.65 (was 0.4). Live: `ophold`
  MGearSabotage held past 430 s, `opcast` MGearSabotage why basekill within the arrival, `kstrike` ring / M >= 0.65 (or
  `why plateau` / timeout), `bcp` `n80` >= 15 at the peak. Open: a far member never joins the ring (Harkonnen dmin 741,
  `skip busy`); Siege Incentives eta 2163-4278 s vs a go near 1300 s.
- [ ] Supply Drop credit (batch 14): `shared._drop_credit` reads `sdcamp` / `sdz` on the base zone (drop casts once 3
  non-mech armies stand within 250 of the base); the projection then ends 60 from the base, floor 0.15. Live: `sdrop see
  basekill` n >= 3 then `cast basekill`; far stagings in `muster`/`approach` when a drop is held. Open: a 90 s drop vs a
  spread column, `BC_DROP_IN` 60, the `bkdrop` slot row.
- [ ] Campaign binding (step 8): `_bk_target` reads the faction's `vtgt`; `bkstate.camp_base` binds base (`bcb`) and
  generation (`bcgn`/`cg`); P, M, ring sums, kit and wave posts count only bound members; a fallen Corrino base rebinds
  cg+1. Still on `get_mainBase` of the target: annex/scoring:187, opsbrain/casting:558, heal/retreat, doctrine,
  dmz/peace (-> `camp_base`). Live: `bcamp state` tgt/cg, M < P while refilling, `kring` then `kstrike` (`bcamp act`
  values), `opcast` why basekill and `bkdr`/`bkbal` name the same base; casts and holds follow a rebind.
- [ ] Wave hold vs losses: `retreat.adj` is sampled before the hold. Trace a member between `kring` and `kstrike` and
  through its exit; decide premature / necessary / conflicting before adding a hold.
- [ ] Rotation owns the army until release (`micro._our_hold`, `strand._nearest_home`, `ROT_HOME_R` 40, `ROT_CAP` 150 a
  guess). Live: `rot` hold/out/back/in/end/dead with `hp0` (return at >= 70%); no `dact` without `src` on a rotating
  army before `back`; a worm flee still gets its Move. Repeat across seeds before deciding rotation helps.
- [ ] Kit ops: Defense Sabotage on the base zone under the Breaches arrival condition. Live: `opcast`/`opfail`
  MGearSabotage why basekill; zone target unverified. Base-kill op casts and raze retreat holds read `bks.camp_base`.
- [ ] Campaign go trace (fast match): `kring`, `gather`, `kstrike` (reason, ring, M, members), `direct`, `in80`, `bcp`,
  `window`; pre-commit exposure, participation, damage retained; review `mudead`, `capyield` for conflicts.
- [ ] Not built: the switching rule's "kill close" test; the anvil (Plan B: strike when the defender's army `Da` stays
  under half its median for 60 s; `window` rows are the shadow).
- [ ] Siege order trace (`arm` rows, `uleave`): 33 real `removeUnit` leaves in `20261216-102437` remain to read.
- [ ] Research requests (`rules/research.py`): the campaign (level 2, deadline from `bkd`) is the first owner. Live: first
  `rsteer` at level 2 `why pick, pick SupportStructures, req 1`; Atreides `tree`; chain researched after the pick; no
  research stall during `gfx st wait`. Next owner: an opportunity request.
- [ ] Siege success (batch 15-16): Liberate won 28 of 198 (Pillage 228/330, Annex 349/449); causes fixed: raid skipped
  `aimod_vsupc` while a drop was held, a ride assumed after a refused ride (`build_raidsup`, ride.py), and the join
  sized over 90 s vs gate 1d's 280 s (`siege_window`, siege.py, map `sfw`, `join` `win`). Live: owned-village `join`
  `win` 280 (Pillage 160), `sact` M >= the gate's `theirs`, siege-kind `wfail` InsufficientSupply near 0, Liberate
  success above 28/198. The Action cancels (strat press drop 24, Cease Fire 23, fight retreat 21, `drain` 8, owner's
  Peace 8) each judge a lost battle; `VSUP_PATH` 1.3 stays an estimate.

## Open: commands and ownership

- [ ] Order loops: rally skips armies on an Investigate order (`INVESTIGATE_T`, type 7). The Sietch Waiting cancel is
  `InvalidMoveSlots` (`findPositions` finds no free cell beside the target from the army's side, REVERSING). fast8
  `092352` (Discovery + rally slot test): 0 `InvalidMoveSlots`, 0 rally rows on `ot 7`. Unseen (5e4d51a):
  `common._slot_test_units` (each army's own position, n = the order's armies) for heal keys, strand / rsguard / leash
  home, muster staging and the Resupply wrappers (`empty-resupply`, `noslot-resupply`); `hbad` / `heal-dead` / `hdead`
  removed (Defense `dwf` stamps stay). Live (fast8): no Resupply / heal / Patrol `waiting_cancel` to a sietch, `rsnoslot`
  and heal `noslot` rare, flood cost in the `cost` block. Open: rally `dstop` on Patrol (x65) / Resupply (x37); Regroup
  jams and a target with no path (Carthag) are no longer routed around.
- [ ] Assassination at peace (unseen): assassination needs no war, but vanilla's addOrder completion closure declares war
  on arrival for every action (Move, Investigate, SendAssassin too), and order-war refused that war, so the order
  looped (745 cancels, fast8 `053641`). `build_order_war` now asks only for ArmyFight / ArmySiege; `build_order_nowar`
  makes the closure's declareWar a no-op for other actions; `build_assassin_gate` removed. fast8 `092352`: 0
  SendAssassin cancels (loop gone) but no assassination order at all, so the peace case is unseen. Live (fast8 Smugglers):
  SendAssassin orders reach `phase` and arrival, no order/stop loop, no `dwar` after one, no `rpblk src order` for
  them; `act war why order` still on a real siege/fight at a peace partner.
- [ ] Retreat ownership (audit commits): after arrival the old Flee Move must not block attacks (even within 30 s); a
  refused retry releases the march; a strike ending during a retreat or emergency exit sends no stop Move. Compare strike
  starts (`n`) against successful `dact` ArmyFight rows; `micro.flee_owned` (accepted Flee Move, point not reached within
  `FLEE_ARRIVE_R` 20, max `FLEE_OWN_MAX` 30 s) makes `_attack_resend` yield and strike skip a fleeing army.
- [ ] Move + ArmyFight conflicts: `command_conflict` micro/micro near 0 (`rpt` stamp, `REPOS_OWN_T` 2 s); no Fremen
  conflict with `strike.build_strike`; no army left without a fight after repositioning. Unseen: the capture leash
  owns its occupier until it reaches the point (`clt/clx/cly`, `micro.flee_owned` keys), so micro's attack-resend
  yields; count pairs by game time `g` (strike's 14 were a wall-time artifact, 0 in `g`). Live (fast8): `micro -> spos
  Move` at most one per `capl` start, `spos Move -> ArmyFight` 0, `capconflict` not up. Open, no harm shown: `_do_on` stamp
  needs an Attack-site-only hold map; militia target switching; distant melee targets. Tool: `tools\ownership_report.py`.
- [ ] `_take_army` (commands.py, the one owner of an army leaving an order). Live: whole.rally 0, rally rows >= half of
  baseline and n moved up, Regroup orders that lost an army still reach Engage. Vanilla addOrder steals from Defense /
  Resupply / Patrol still cancel them.
- [ ] Rally timeout: give-up clock per D neighbourhood. Live: no giveup/commit(time) within 55 s of a D's first rally
  row (was 20 of 113); watch rally runs > 180 s. `aimod_defend`'s dhl also gates at 1.0.
- [ ] Mission ownership tie: a match where a vanilla Defense/Patrol pick ties an owned member (`claimx` held == ask).
  Campaign members stay listed in vanilla Smugglers Patrols (`capconflict`); the Patrols never commanded them.
- [ ] Recheck pressure in a matched run: faction, target and action from selection through order, arrival, completion and
  retention; split early drops into no order and cancellation; compare unique IDs with arrivals; `rw` for raid, Annex
  apart; missed home defense and force lost per gain. `_press_force` counts committed members and eligible spares.
- [ ] Worm: `.\mod.cmd check-worm` (scenario `wormtest`) exit 0 = three warned episodes per order kind; Resupply
  survives, release moves only in Regroup, nobody eaten while held, a standing army is re-sent never `wlet`, `wsafe`
  closes each episode, every `weaten` has `moves`. `222507`: eaten Atreides trooper fled to rock 3 times with no mod row
  naming the mover; `wfree` now names the writer (`src`); a walk-back with no `wfree`/`dact` means hook the engine's
  chase / auto-attack path.
- [ ] `.\mod.cmd check-lardah`: rerun. The "Authority 500" log (`20261216-080013`) predates `resourceCaps` (20c903f);
  Authority shares Influence's cap path (`stats[0].baseStock`, live in govlead: Influence 1200 at g 0). Expect `snap` g 0
  Authority 1500, `bcamp act pinx`, `footcap` at Lardah, `wesc`; if still 500, decompile the start-stock clamp.
- [ ] Memory: the `noRender3d` testbed option was the leak: its patch replaced `h3d.scene.Scene.render`, so the world
  scene's per-frame `syncRec` / `emitRec` / `ctx.done` never ran. With it every long match grew +1860..2456 MB per game
  hour (all-vanilla `033510` too); fast8 `092352`, rendered, +592 MB/h, and the same speed (7.5x -> ~4x over 20 min).
  The option is removed (c53a202); all scenarios render. Live: `mod log` "working set growth" near +600 MB/h; if not,
  `vanilla4quiet` (`LOG_OFF`) next.
- [ ] Speed: at speed 8 every match slows from ~7.5x to 3.3-4.5x real time over 20 min; the all-vanilla match too
  (7.8x -> 4.5x), ours ~20-25% slower late. `cost` row (75dac6b, rules/cost.py, switch `COST_LOG`): per-section real
  time of our code (chain rules, `tick`, `aware.scan`, `vanilla.updateBlockers`, `obs.*`, `log`, `redir.*`) every 60
  game s; `mod log` prints the top sections. Same commit: `aw` computes power only for our own and listed armies;
  `aimod_pw` memoized per game time (map `pwc`). Measured (live fast8, 111 `cost` rows): our code is ~2.6% of wall time
  early, ~3% late (`tick` 2.0%, `log` 0.25% flat at 20 us/call, `obs.*` + `aware.scan` ~0.6%); the match ran at vanilla
  speed (minutes 14-18: 4.1-5.1x vs `033510` 4.4-4.7x), so the slowdown is the game at speed 8, not our rules. Growing
  sections (army loops, each < 0.4%): rally 24 -> 97 us, intel 36 -> 82, aware.scan 38 -> 74. Largest: the wrapped
  `AIUnits.unitMicroManagement` 170 -> 1293 us/call (5% late), vanilla's time plus our heal-sort hooks. eafd056 adds
  `vanilla.<fn>` slots inside redirected wrappers and `hook.unsafe` / `hook.threat*` / `hook.own` laps. Next fast8:
  `redir.X - vanilla.X` = ours; if the hooks pass 1-2% late, memoize threat / own per game time like `pwc`.
## Open: other behavior

- [ ] Construction (econ.py): VillageUpgradesLimitReached (157) twice at one village capacity state scores NaN there
  (`esteer` why `full`); ban per (village, kind) in `bstc`/`bstg`/`bstgt`. Live: `bstall` r=157 ~1 per (village, kind,
  capacity state); no village loses two buildings to the replace path; none idle with free slots.
- [ ] Turret lethality (`TURRET_H` 1500, guess): one clean sample (Smugglers at Birnin, 130 s: 6.3 life/s vs ~5/s
  baseline). Needs one army sieging several 2+ turret villages with no defenders plus a main-base siege (`mb` true);
  take TURRET_H from the excess over the cv-0 baseline in `mod log --score` 'siege fire'. No reinforcement of a
  running siege; raid relief underestimated.
- [ ] Oppression (`oppress.py`): casts on the best-net village (net = P x 0.2 + Feyd bonus - Manpower cost x 4 x mv).
  `190930`: 68 Success, 12 IsInCombat, 94 rebel armies, `soln` +177 in burst / -104 aftermath. Live: IsInCombat near 0
  (the `InCombat` skip is a guess); `opick` `cr`/`fy` read true; compare `soln` and rebel armies with a non-casting
  match on the same seed before raising `OPP_REBEL_DAYS` or adding an aftermath term.
- [ ] Resupply deaths: 437 of 853 `odead` on Resupply, 6.5-8.9% of Resupply orders end in a death, armies reach
  vanilla's retreat at ~5% hp (mostly from Military missions; not path/cover). Batch 15: in `nopow`, ours <= `RETREAT` x
  neutral power within `FLEE_R` -> balance 0 (`retreat` act `neutral`, `en`/`my`); `odead` `lr%`. Live: `en` > 0 at all
  (27 retreats seen once, so neutral armies are in `State.armies`), Resupply deaths below 6.5-8.9%, no Defense re-order
  loops. Open: mission release at a life ratio for faction fights (live A/B).
- [ ] Neutral raiders: `aimod_neutral` counts a raider bound for another faction only within `NEUTRAL_AT` 60 (guess).
  Live: `strat` drop `hn` > 0 only for raiders at the village; no fight with a "neutral" raider at 60-250 (else raise it).
- [ ] Operation zones (`rules/opzone.py`, row `opz`): an army under Toxic Vapors/Orbital Strike leaves for the nearest
  op-free zone; shares the emergency hold with rotation. Live: `opz` left ~90 after a cast, rpm vs data, `go` then higher
  hp and no return; `rot` rows unchanged. Forced by `.\mod.cmd check-opzone` (exit 0 = every cast `ok` 1 with an `opz`
  row). Unverified: Ability id = sheet row index, null caster accepted.
- [ ] Toxic Vapors (`opsbrain/vapors.py`): cast when life removed from standing non-mech enemies >= `VAP_MIN_L` 60000 and
  >= `VAP_FRIEND_K` 3 x ours there (guesses). Live: `opcast` MToxicVapors `L`/`Lo`/`n`, `opz` rows, `opfail` reasons,
  `ophold`. casting.py is at 1299 of 1300 lines.
- [ ] Cease Fire (`rules/cfire.py`, site 6 since batch 16, fired 4 of 4): keeps the order when the block ends within
  `CF_WAIT_T` 40 s. Live: `cfire` wait/drop with `left`; a `wait` order survives and keeps gauge progress (assumed); if
  it ends `Fail` in Action set `CF_WAIT_T` 0.
- [ ] `opvan` target: `ops-target` wraps `MissionManager.onOperationUsed`; every Cell Search `opvan` carries `s`.
- [ ] Forecast: `fco` committed (full), `fco_t` timely; the launch record (`sfo` `sft` `sfa` `sfv` `sfm`) is read by
  `sact`; Pillage (raid.py, no `sfc`) is covered only if raid passes the attack flag (verify Pillage `sact` fo non-zero).
  `ft` ≠ `H`: compare H with `ftm`, M with `fo`. If late armies explain Action losses, switch tasks/hunt/strike/bkcamp to
  `fco_t`; committed stays full for the Fremen Ashmon case (447 away read 0 vs 0).
- [ ] Economy: compare `econ` cover with actual stock at obligations in normal starts; separate one-off spending and
  temporary modifiers from persistent shortages; count existing reserves before proposing one.
- [ ] Operation reactions: decided. Sleeper Agent bias: not built (its zone trait `TSleeperAgents` is `displayed false`, only the owner's `TSleeperAgents_Owner` shows, so the victim cannot read it as public; the effect is a 100 hp / power 12 temporary unit on half the deaths). Probe Setup vs Fremen: not built (`aiProhibited`; no log shows a fight lost to unseen Fremen, and no observable says when one is unseen). Open, bkcamp owner: the go waits `BC_KS_KIT_WAIT` only for a Defense Breaches already held (`bkcamp/phase.py _kit_held`); counting one started (`getStartedMissions`, same id) would let it wait for an op about to finish. Verify base-kill op timing first (no `opcast` MDefenseSabotage in the 12 newest logs).
- [ ] Task board is observational: match each proposed displacement to the armies both tasks need and their deadlines;
  verify the better task could use the released force and holding both was infeasible.
- [ ] Other questions: [CANDIDATES.md](docs/strategy/CANDIDATES.md); also veteran Militia / Border Defense research
  under pressure, force peace for a besieged main base, contact tension step 3, intel memory, peace gate part 2.

## Open: goals, steering, testing

- [ ] Pilot: `bench.py status NAME` or `bench.py new NAME --tier pilot --vanilla`; verify initial stocks, actual seats and
  slot difficulty; two runs only check setup; use comparable horizons and several seeds
  ([benchmark limits](docs/TESTBED.md#measuring)).
- [ ] Capture-only steering: use a valid target; check `gfx` weight, lead, waiting, progress and release against the
  director; trace the target to actual ownership; no new verbs until consumer, completion and cancellation exist.
- [ ] Steering lifecycle (offline replay passes): live steered match with latency: a village we just took is absent from
  digest `targets`; a phase event `to=N` shows `ph=N`; one `goal_done`/`goal_expired`/`target_invalid` per revision;
  `budget.left` rises after a rejected `gack`. Reload and superseded revisions untested.
- [ ] Steering impact: autonomous vs random vs provider on matched seeds and factions; digest size and delivery faults
  apart from target retention, cost, progress. Open choices: audience, model, host, steered factions, stances, review
  budgets, digest source, campaign control scope.
- [ ] Fast testing: measure speed and rendering changes independently (game-time throughput, log volume, comparable
  outcomes); one match at a time.
- [ ] Mixed play: one manual human match (O only, no P, no `mod match`): no tick row carries the human's faction;
  the 1-vs-3 benchmark series (`vsvanilla`).
- [ ] Mod compatibility: `modded` scenario live (no `opcast` naming another faction's op, no crash rows). User decisions:
  ship a whole `data.cdb` or move the 16 value edits into the boot patch; whether `launch` auto-uninstalls a stale pack.
- [ ] Remaining `any` log tags (44 of 1818 fields): tag only where a reader needs it.
- [ ] Refactor steps (each needs one raze match; they change emitted layout): three target pickers as one scan, raze
  loop as classify-then-dispatch, one micro wrapper per site, `build_retreat` as stage emitters, per-go records.

## Coverage still needed

Reproduce the case deliberately; if it does not occur, record the missing condition and defer or change the scenario.
An unexercised branch has no gameplay verdict.

- Rules: coalition pressure (BK_SPLIT), joint attack, urgent attrition, ETA clamp, Corrino Pyre, hero rebuild, air /
  drone / artillery styles, modded content, water by wind, stall ban, wonder steer, airfield first, slot reserve
  (`tresv`), Underworld HQ reserve.
- Armies: worn picks, desert chase, disengage vs contests, sabotage timing, resupply loop, rally claims, stealth at our
  village, anti-air counter, siege memory, far launches after a failed ride, stuck worm plans, concession reopen, capture
  guard, raid `behind`, Defense gate + doomed stay, rally reach, capture top-up (`drain` hold), Patrol `there`.

## Ruled out and constraints

- Launch patched games through Steam; direct `D4X.exe` runs can report JIT failures even for working builds.
- Keep every emitted function's register frame under `bcheck.FRAME_BUDGET` (128 KB); inline trap handlers once grew one
  to 528 KB and the game quit at the first AI frame. An emitted `MakeEnum` must match the construct's parameter count
  (bcheck rule `enum`).
- Use `AIEntityGroup` for ArmyFight and live order scans, not `Unit.aiOrder`. Read contest state from the structure's
  siege component. Smuggler HQs in hostile zones do not count as home.
- Temporary armies leaving lost fights are deliberate vanilla behavior, unchanged by user choice.
- Do not revive data-only storm avoidance or power-loss cancel constants that no code reads. Console `report` is a static
  audit; shipped AI logging is stripped; release quickStart is disabled.
- A main base permits one faction's siege. Direct commands replaced the lead / supporter Raze order; members muster on
  their own land because waiting in enemy land drains supply.
- Older campaign runs overestimated arrival power; phase and ring gates use different measures: check the active gate and
  travel before changing a ratio, and keep field defense distinct from base gun cover.
- No link was found between abrupt defense readings and backward phase changes; recheck only if traces show it.
- The retreat latch does not resolve per-army role changes; raw micro-call percentages from old logs cannot be compared
  with change-only observations.
- No Smuggler micro-None anomaly, unbounded map leak, harvester re-entry into a hot field, or missing special-village
  reach was found; do not reopen without new evidence.
- Vanilla `isEnemy` is `!isAlly`, so truce partners count as enemies in vanilla Defense groups, worm tests and
  Action-phase ArmyFight (handled by `dtru`). A pillaged or liberated village is untargetable 20 days.
- Memory growth is not our AI's decisions (all-vanilla match grew as much); `buyx` "buy Invalid" is vanilla at the CP cap.
