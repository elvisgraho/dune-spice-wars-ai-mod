# Current work

Behavior rules: [AI-POLICY.md](docs/AI-POLICY.md). Engine facts: [REVERSING.md](docs/REVERSING.md). Commands and
log rows: [TESTBED.md](docs/TESTBED.md). Done items are deleted, not annotated; git log holds the history.
Last checked against archives: `20261217-221611` (build 5930df2, killplan), `211827`, `173548`.

## Status

- Pinned build 26892463. A match runs only through Steam; close the game before `testbed`/`install`.
- Pushed 689d0d3 (checked: bcheck, opzone, suite 745 OK): Built (114)-(130). `125938` (normal start, Normal AI,
  689d0d3): Atreides won by Hegemony g7504 (20.5 min; 112940: g6881). Final Hegemony Atreides 29.1k, Fremen 22.5k,
  Harkonnen 22.1k, Smugglers 21.3k (112940: Smugglers 15.9k). Snaps with Solari below 0: 3 of 1004 (112940: ~230);
  Smugglers 34 structures, `spp` 238. Seen at once: 0 `vstrike` rows (the coalition never struck the leader), Atreides
  ended on 20.5k unspent Solari. Analysis agents read it against the Check lines of Built (114)-(130).
- Pushed c563968 (checked: bcheck, opzone, suite 732 OK): Built (92)-(113), the testbed `aiDifficulty` knob and the
  realistic `normal` scenario (the game's own start, Normal AI on every seat, all victories). `112940` (normal, c563968,
  the first realistic match): Atreides won by Hegemony g6881 (18 real min). `vheg h` A / F / H / S: g3600 14000 / 14022 /
  14408 / 10776; g4800 19679 / 19618 / 17532 / 13769; g6600 28621 / 22314 / 21104 / 15928. First leader response g5270
  (Atreides about 24k): all three `bkill` lvl 1 disrupt / deny villages, none higher. Debt: Fremen Solari -614 (g3600),
  Smugglers -1051 (g4200); Authority idle at the 500 cap (Harkonnen, Fremen); Atreides 11k Solari and 650 Influence idle
  at the end. Agents reading it: the leader response, the economy at normal stock, expansion and army use, the
  Landsraad / CHOAM / agents.
- Pushed fa15e6b (checked: bcheck, opzone, suite 717 OK): Built (81)-(91), the frame split, the probe stubs. `100309`
  (killplan, fa15e6b): Atreides won by hegemony g3089 (9.3 real min); base 40000 -> 38016. Failed: (87) `Mc` counted
  `gfar` / `gofoot` armies (one member marched); (90) `bkill` lvl 1/2/1 g2670-2830, `fin` 31 vs real 10.6 at g2770.
  Not reached: (81) (`kroute` nb 0 x19), (83) (0 `cfire`: the foothold siege is bkcamp `ArmySiege`, not an order).
  Partial: (84), (85), (89) (the winning Marnit had no member row), (91) (`areach` 12-19 at wat 20-41). Held: (86).
  Merged after: Built (92)-(113), test fixes 7cf9b81 / 1d92f27 / 15aed18. Not taken: late Crafts
  Workshops (tuning). The denial `need` already prices a running capture (`dn_run`): Run-riyah's 117 short was our
  own siege skipping the cost test (the Sadnih fix); it landed by `footalt`.
- Pushed 9684599 (checked): Built (66)-(80). `091121` (killplan, 9684599): Atreides won by hegemony g3946 (10.2 real
  min); no strike reached Arrakeen (life 39925/40000). Working: Built (68), (72), (73). Contradicted: (71) -> Built
  (86); (80) -> Built (90). Built (75) held (every `footgo` ended in `footann` Success). Fixed after it: f87a11c
  (`mtrd` repeated `en`); b398512 (cfire `cf_np` placed twice); 1c2b3f6 (bcheck reads); fa15e6b (probe stubs). Frame: `_arrive_gate` is emitted once per flag
  set (`aimod_agate_*`, `bkcamp/shared.py build_agate`, built in behave.py after `ndland`; the probe runs it,
  `Probe.agate`, smoke `test_agate_runs.py`): `build_bk_campaign` 16810 -> 13506 registers (bcheck budget 16384).
  Built (83) (aac24b5, unrun; overturns the Action wait of 3c1d971): Fremen's Annex of Ur-Al'gah waited out two
  `MCeaseFire` blocks (g3104, g3230, `cfire wait short`, ~180 s; `sfire` `pr` 43 kept across the block). `cfire.py` in
  Action now waits (`gauge`) unless the block outlasts progress x 180 s + the walk to the nearest other village and back
  (`pivot`: vanilla's cancel runs); no other village -> `noalt`. `cfhold` (base zone) unchanged. Check: `cfire` why
  gauge / pivot / noalt with `pr%`, `walk`; a `pivot` followed by a pick on another village.
  Built (84) (a96dac3, unrun; overturns a59c4fd's reach exception and BC_STEP_GAIN 150): Fremen `footx` why 4 `nc` 0 at
  Authority 500 g835-2865 (staging a sietch 365 out, max supply ~124). A step is now any village nearer the base than the
  staging that `_village_leg` lets the stack walk to. `footx` gains `ng`, `nl`, `ms`. Check: `footx` `nl` vs `ms`,
  `footcap` step, `footann`; `nc` 0 with `nl` > 0 = the reach (water) is the limit.
  Built (85) (e800bce, unrun; overturns 2d945da's stale-cost race reading and 6c0e8e9's why-5 hold past a wait; answers
  Built (78)): Harkonnen's `bkden` dropped 4-10 neutral Annexes per pass g880-3570 (au 195-458) with `footx` target
  none (why 4, stale `foot_cost`) or power-bound (why 5, pb 51-420k vs pn 1.0-1.5M). The race reference now needs a
  fresh `bcfnt`; `bcfid` lets an Annex costing <= idle days x Authority income through. Check: no `bkden` with `footx`
  target none; Annex orders land; the foothold still starts when armies free.
  Built (86) (7bee597, unrun; fixes Built (71) for Atreides): the DataCenter `cdem` g1118 came under its own base siege
  (`esteer why defend` g848-3106), whose filter then dropped the workshop; the slot went to a MilitaryBase.
  `_passive_swap` returns while `own_base_siege`. Also seen: that `cdem` came at Intel ~92 (the 500-Intel clause
  failed; pricing left). Check: no `cdem` during `defend`; `cdem` -> workshop `bstart` within ~120 g after; Intel at a
  DataCenter `cdem`.
  Built (87) (81b0971, unrun; narrows 75b39db's go on reach): both goes passed on Pm 1.32M with the reporter's own M
  618k; Fremen's 883k was `gfar`; columns met 250-510k of defenders apart. Muster -> go now also needs the coalition's
  mustered power `Mc` (own gated in-circle power + members' `bcmo` posts) >= kkill x Da; after BC_MUSTER_MAX the old
  test goes; no wait under the anvil. `nogo low` = "nothing on the ring yet", not a refusal. Check: `phase` `Mc` before
  `to 2`; the ring bar met at the first `onring`.
  Built (88) (56899c6, unrun; refines 01b1003): Diplomatic Congresses forces truce on its winner, and in killplan every
  candidate is at war with the leader, so one coalition war always ends; Smugglers 220 + Fremen 110 picked Harkonnen on
  a tie counted with minor houses' votes. An equal score now goes to the votes factions placed, else the lowest
  `aimod_fpow`. Governor / charters: no defect (killplan blocks Political; CouncilEye / WaterSellerUnion were Atreides'
  `surp` clicks; Fremen has no seat; Smugglers' Standing 200-242). Check: `cnact` DiplomaticCongresses picks the
  weakest member; `dstat` War -> Peace is that member's.
  Built (89) (514ce0a, unrun; overturns d83778f's finish gate for raid only): 14 `raid skip why race` were on villages
  then in the leader's public slots (`public_slot_uid` gated them by `fin` 1-9 d vs landing 5-75 d). Raid reads slots
  ungated; `capcontest.pa_near` makes a neutral the Atreides leader can Peaceful-Annex within CAP_PA_NEAR_R 350 of its
  land a denial target while its finish is within CAP_PA_FIN_D 45 d (yields to the campaign's `rcamp`; Annex first;
  peace members keep the reach). Rabnah (700+ out, not siegeable) is out of raid reach; Harkonnen's Ur-Al'gah Pillages
  ended Cancel by vanilla micro (unread). Check: `raid start` on `pu1`-`pu3` villages and on neutrals near Atreides
  outside campaign phases 1-3; risk: more neutral Pillages.
  Built (90) (35d7d0c, unrun; overturns Built (80)'s stock prior 200, 464f793): Atreides `au` after each purchase was
  3-51, so the prior made the next village free and slots landed together (`fin` 6 at g3330). A public Authority
  ledger (`vheg sk`: starts 500, income in, Annex cost out at first sight of a capture) replaces it; offline replay
  still reads early (12.8 vs 26.9 at g3140). Victory: `VK_FLOOR` keeps a rejected running intervene's days for the
  fresh estimate, which ended the `bkill level` 1<->2 flip (fresh kd 3 vs the `arr` go's kd 10, elr 6). Check: `sk`
  vs `econ au`; `fin` near real; no level flip; intervene still launches with a far finish.
  Built (91) (619883f, unrun): Fremen sat at 5.3 water/day g1020-2460 (au 500, `areach` dropping 10-17 candidates per
  60 s, no Annex g372-2533, last at 21.4k): nothing bought water (grow owner took Outpost Logistics and the military
  chain; vanilla weighs Desert Trekkers for the Military AI type only, done g2504; `wrank`'s Wind Trap lost to the value
  model). `reachwater.reach_short` (last launch NotEnoughArmies / ArmyNotStrongEnough and net water < REACH_WAT 25) gates
  a research owner `reach` (RR_P_REACH 47, bit 32: the faction's water development) and score rule `reach-water` (Wind
  Trap / Dew Collector +100 +10 x wind, row `rwater`). Owner test trimmed to a run check. Check: `rsteer` DesertTrekkers
  `req` 32 at the first refusal, `wat` 15+, `apay` after, `rwater` at the windiest village, `areach` drops stop.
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
  (removed by Built (149)). Check: `lost` `ld` < `want` on every drop; Influence under `cap` at `cnf`. Speaker reroll, cancel and the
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
  CommandPoint < MAINB_CP_FREE 3 and its Solari is in stock; Recycling Vats +MAINB_RANK more while `reach_want`, and
  the hold never holds Vats then; `rwait` adds `hk` (holder) and `rp` (vanilla reservations above priority 3). Check:
  Atreides `rwait` sc >= 58 for Main_Command, its `bstart` well before g5160, Smugglers Vats `bstart` before g5123 with
  no `rhold` on it while a `trippick` lack stands. Incoming Plascrete requests: Built (147). Agent on: the district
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
  Built (139) (d6978e9, unrun; refines 619883f / 057b243 and 6fba72c): `125938` Smugglers' water stalled at 25-33
  g720-4300 (`footx` why 4 `nc` 0, 35 rows g1845-3330; `trippick` lack 96-121 rows per 500 g in g2500-3500). The reach
  owner was asking all along (`reach_want` held in 26 of 28 windows, `rsteer` why `have` from g2738): research had no
  source left after Guerrilla Tactics (g625) and Criminal Past (g764). The unused levers were Main Recycling Vats (+10
  +1 per Dew Collector, picked from g751, held by `bstall` / `rhold`, landed g5123: water 43.4 -> 57.3) and the UHQ
  Water Thieves (+3..+6 water each; built 5 times from g4902, gated by the 9-water host floor). The reach owner now
  walks REACH_ORDER (`research._ladder_key`: the Military T1 source, Local Dialect Studies' per village, Criminal Past's
  per HQ); Water Thieves scores UHQ_EXT_BASE + 0.3 x host water x UHQ_REACH_WATER_W while a fresh lack is read
  (`uhq._reach_water`, capped by lack / MS_PER_WATER, no host floor); `uhq-goal` also needs the stock to cover the face
  price (125938: 26 `uhqtry` MissingResources, all `rv` 0, `sol` 234-390 under the price). Check: Smugglers `bstart`
  WaterSmugglers before g4500 while a `trippick` lack stands; `rsteer` CriminalPast / LocalDialectStudies with `req` bit
  32 only after the first source is `done`; no `uhqtry` after a `uhqgoal` with `sol` under the price. Agent on: Main
  Recycling Vats as a water lever and its `rhold`.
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
  ended with 21 HQs; its 26 MissingResources were the stock under the price (closed by Built (139)).
  Built (129) (2bce28e + c92b592, unrun; refines 057b243 / Built (127)): the campaign's foothold pick asks for water
  when every candidate is out of supply reach. `bkcamp/muster.py` `_village_leg(lack=)` keeps the smallest shortfall
  over the pass (`reachwater.min_lack`); at the `footx` why 4 exit `reachwater.note_pick_lack` writes it into the same
  `rneed` record, only when candidates were dropped for reach (`nl` > 0) and none was left (`nc` 0): a pick with a
  reachable candidate asks for nothing. Evidence (112940): Smugglers `footx` why 4 `nc` 0 `nl` 8-12 g1215-1770 (ms
  125-145, no failed `trippick`, first `rwater` g2966); Atreides g2530-5350; Harkonnen g540-1940. The claim-loop
  gates (`mskip` `gs` 0 here) test current supply and feed nothing. Check: `rwater` / water research during a `footx`
  why 4 `nc` 0 stall; none from a pick with `nc` > 0.
  Built (128) (de54789, unrun; closes Built (126)'s raid item): a strike member's raid leaves the leader's other villages
  to the strike. `rules/raidlaunch.py`'s candidate scan calls `vs_yield` (the strat press's predicate: the member's own
  fresh `bcvsf` post naming the leader's V) after the main-base skip; neutral and non-leader villages unchanged, a
  village with an order is no candidate (an occupation under way finishes), V stays held by `bcffc`. Evidence (112940,
  pre-strike build): 326 raid rows on Atreides villages, 87 `refuse weak|ready` on Alifras, Gur-nun, Mimwahad, O-waz,
  Aynha past every candidate filter. Check: with a strike on, a member's raid `start` / `refuse` rows name V or
  non-leader villages only; the strike lands with its full packs.
  Built (127) (057b243, unrun; refines 619883f's refusal-based reach gate and 3289c71's walk shortfall): proactive
  water. 112940 Smugglers `trippick` cst 119 / cap 98 at g2081 with no refused launch (`aend`), so no water request at the
  g2180 research pick; vanilla's Advanced Engineering then held the slot to g4837, Guerrilla Tactics never came (`ms`
  95-140, `nolaunch NotEnoughArmies` g3680-4049, one Dew Collector g3968). Now `reach_want` (`rules/reachwater.py`: a
  fresh `rneed` within REACH_NEED_MS, no refusal needed) drives the research reach owner and the `reach-water` build
  rule; the Annex scan (`annex/scoring.py` `areach`) prices every candidate each pass so the nearest unreachable village
  writes `rneed` before the faction waits on Authority (drop / Peaceful Annexation still gated on a refusal or focus,
  `rkfo`). `reach_short` stays the denial wait's reading. Check: `rsteer` why pick for the water source after a
  `trippick` cst > cap (need <= 180) and before any `nolaunch`; `rwater` earlier; `selfsup ms` +45-90. Watch: the scan's
  per-pass cost (every candidate x army, A* cached per target per VSUP_WALK_T) in `bench` frame time.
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
  reach / cref. Smugglers' grow owner asks Guerrilla Tactics (+15 water) then Illicit Methods (`research.GROW_EXTRA`,
  KEYS 9). Check: Smugglers `rsteer` picks, `snap wat` / `selfsup ms` rising, `raid` act launch on neutrals, `pillcost`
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
  Built (113) (f7accb6, unrun; refines 68247e9 and 27e6ad0): 100309 Fremen at Arn-Al'nit g1840-1858. `footcap` g1840 P
  835684 vs bar 834709; the siege fight cost 3% power, so g1845 `footx` why 5 (pb 811791 < pn 834709) ended the pick
  before the occupation, and 68247e9's occupier exemption could not hold it. That pass claimed nobody, the member stamps
  aged past CLAIM_TTL (`bcgo` age 8 g1848), and the claim loop's fight gate renews only a live stamp, so the fighting
  armies were never claimed again after the g1850 `footann`; vanilla's Resupply took them g1857-1858.
  `bkcamp/capkeep.py`: the power test (scan and pick) is skipped for a village whose siege we hold (occupier or
  `besiegingFaction`); the claim loop renews an army the `bccap` record holds for the village whatever its stamp says.
  Check: no `footx` between `footcap` and `footann` while `footsg` bs is ours; no `bcgo` near the capture; the capture
  lands within the Annex time. Unverified: `besiegingFaction` at g1845 (inferred from bs at g1840).
  Built (112) (4ded5fa, unrun; refines the baseline RES_VALUE reading): 100309: the value model priced the Atreides
  Plascrete Factory (+10 Plascrete, 20 Solari + 2 Water upkeep) at -20..-52 all match (345 `esteer value` rows): the need
  term read a flat 30 / day target against `pcn` +60-83 (a surplus) while the 500-Plascrete picks waited g848-2717, and
  read 18-25k idle Solari at `soln` -199 as short (value 2). `rules/need.py` (from `econ._res_value`): the target rises
  by the waiting pick's shortfall / 10 days (map `rvq`, beside `rvs`), the bank rises to its cost, and stock above the
  bank counts as income over 10 days. Check: `rwait`, then `esteer` PlascreteFactory `new` > 0 while `rhold` stands,
  `bstart` factory, `pcn` up; Solari-upkeep buildings not priced down by idle Solari. Unverified: the stock-as-income
  effect on Manpower / Influence / Intel prices.
  Built (111) (68a2729, unrun; extends Built (110)): 100309 `sk` read 55-73 over `econ au` at g190-250; the sinks were
  two army Annex siege starts (au 467 -> 415 g184, 423 -> 374 g246), seen by the ledger a scan late and at the price read
  then. An army Annex occupation is now debited at the price its start paid (`_paid_annex`:
  `Structure.factionData.map[faction].lastCaptureCost` + `lastCaptureNoRefund`, replicated state); no private sink was
  found (the stock stays intel). Check: `vheg sk` against `econ au` right after an army Annex start.
  Built (110) (5966a91, unrun; refines 35d7d0c / Built (90) and 47863e5; Built (101)'s `VK_EJ` bound stays): 100309
  Atreides `vheg fin` read 13 -> 31 at g2710 -> 2770 because the public Authority queue was in pick order: Marnit (1800)
  went from `pu1` to `pu3` as the armies moved, and every Peaceful candidate tied at 5.0 days (array order broke it). The
  public ledger `sk` ran 17-42 under `econ au` because a Peaceful Annex was debited at the Annex cost (Marnit 264 read,
  212 taken, 0.803: Cultural Assimilation -20%). Now the guess queue reads a set (`_guess_queue`: each slot waits for
  its cost plus every slot worth more Hegemony, against the ledger after all debits), a landing-day tie goes to the
  village worth more (`_village_value`), and a Peaceful Annex is charged at `AbilityManager.getCost` (`_pa_auth_cost`).
  Tax date and amount were right (`taxat` g2251.4 / g3001.45; `td` is floored in the log). Check: `vheg sk` vs `econ au` after each `pstart`;
  special villages in `pu1`-`pu3`; `fin` steady when slots reorder.
  Built (109) (a383747, unrun; generalises 271090d / Built (100)'s Authority-only hold): vanilla reserves nothing for a
  pick short of resources: `checkBuildings` weights one pick per pass, `checkAddUpgrade` answers MissingResources, and
  the pick is kept only by being re-picked (`bpick` ~31 s) until `bstall` bans it at 300 s. 100309: Atreides' Command
  Post (500 Plascrete, vanilla 13) waited g848-2717, banned at g1148 / 1749 / 2352 / 2956, while fifteen 150-Plascrete
  village buildings (vanilla -2..2) took every 150; 500 is ~8 days of its income, inside the ban window. 271090d's hold
  also sat under the turret / airfield / water / wonder bonuses and NaN'd +100 pairs. `rules/reserve.py`: records
  `rvs` / `rvt` per faction and resource, noted by the `checkAddUpgrade` wrapper at MissingResources when payable within
  the days left (`rwait`) and by the Authority pair; the outermost score wrapper NaNs lower-valued pairs costing a held
  resource (`rhold`); ends on Success, RESERVE_T 75 s lapse, out of reach, or a `bstall` ban. Check: `rwait`, `rhold`, no
  village-building `bstart` while a record stands, the pick's `bstart` within `w` days, +100 pairs still built.
  Built (108) (a265114, unrun; corrects Built (103)'s supply reading): 100309 Fremen on Arn-Al'nit: 14 armies at 63%
  supply in occupation range (`oc` Arn-Al'nit, `hz` false, supply flat 135 / 139 g1850 -> g1860) got vanilla Resupply
  8 s after the first `footann` (their claims had lapsed: `ownrel` why `order` prio 30), walked 150 to Qafwan, the gauge
  fell, the capture landed g3020. Engine: `isInHostileZone` is false in occupation range, so an occupation drains no
  supply; vanilla's Resupply pulls below 0.9 supply / life (`AI_UnitSupply_LowValue`). `rules/occhold.py`
  `aimod_occhold`: an army occupying a non-main-base village its faction occupies (action running, in range, life >=
  LIFE_CRIT, supply >= DR_HOLD_SUP) is kept off the Resupply pull in `no_regen_heal` (`stay` why `occupy`). Check: `stay why occupy` after `footann`, no
  Resupply `order` for in-range armies, the capture within the Annex time, no second `footann`.
  Built (107) (07f071e, unrun; extends 4d417a7 / Built (104) and 3289c71 / Built (97)): a reach- or power-held member
  posted no `bcdne`, so every other member read `bkden eta` -1. A reach-held member (`footx` why 4, nc 0, `reach_short`)
  posts its water-source research's finish (`rwdn`, set by the research steer when its pick is the reach key's own chain)
  when `rneed` is within one source (REACH_SRC_MS 45, +10 water x 4.7 max supply). A power-held member (why 5) posts the
  later of its Authority saving and (`pn` - `pb`) / DEN_PW_MP 1090 less the Manpower stock over net Manpower, while net
  CP >= CP_SHORT; unknown when `pb` >= `pn` (the bar is enemy armies) or with no Manpower production. Every time is a
  lower bound. Not built: a time for a stepping-stone capture or a Wind Trap (no row or engine reading gives it); 100309's
  Fremen shortfall (cst 200-251 vs cap ~70) is beyond one source, so it still reads -1. Check: `rsteer req 32` with `eta`,
  then `bkden eta` > 0 on the other members; `footx` why 5 `pb` rising toward `pn`.
  Built (106) (101c9af, unrun; refines e2cc238): `bkstate.own_base_siege` no longer counts a live base-kill campaign as
  a siege. 100309: Atreides' non-military builds were shut g849-2854 (112 `esteer why defend`, 86 `sphold`) while no
  enemy order targeted Arrakeen (life 39925/40000); the real fights were three ~150 s episodes (g1768-1802, g2220-2260,
  g2586-2620). It holds in a fight (isFighting, life below full) or while `aimod_threat` within LOCAL of the main base is
  above 0 (fog of war, movers within HORIZON; read per faction every 5 s; row `sgnear`). A build's walk (720) was
  rejected on the log: at-war armies were within 720 of Arrakeen in 52 of 52 sampled minutes, within 250 in 9. The
  siege rule itself (CHOAM hold, `defend` filter, Command Post first, recruiting) is unchanged. Check: the leader's
  non-military `esteer` pairs score normally with no army near; `sgnear`, `sphold`, `chbuy why defend`, `rsteer req 8`
  at the ring fights; `bdone Main_Command`. Live only: whether LOCAL warns early enough to start the Command Post before
  a strike lands (`sgnear` lead time against the first damage).
  Built (105) (fa2e233, unrun; fixes Built (87)): `Mc` was read in one pass at phase 1->2 and never again; in 100309
  Fremen's 11 armies read M then GFAR (`mflux` g1620.167) in the start pass, and one member marched (525k). `bcmo` now
  counts only armies that pass the march's reach test in the same pass; while no army of the go is sent, a go started on
  `Mc` re-reads the members' sendable power (`bcgp`, `aimod_gobasis` in `bkcamp/gobasis.py`) every pass, and under
  `kkill` x Da the phase returns to the muster (`kgohold`, 2 -> 1). The start bar, the anvil, the fallback and re-arms
  are unchanged. Row `gomc` (mo, gfar, gp, age, sent per member) at each 1->2. Check: `gomc` mo near gp; `kgohold`; no
  M -> GFAR flip in the start pass. Live only: whether the `kdue` slide (first-send slip from unready armies, `skip
  refill` su 12-28) remains once the go starts on real power.
  Built (104) (4d417a7, unrun; extends e800bce / Built (85) and 17faba5 / Built (95)): Harkonnen's cost-bound hold (au
  77 -> 208 g1167-1534, no Annex row) cost one neutral Annex for nothing: its foothold landed ~30 g after Fremen's, and
  Fremen's reach held the go. The muster posts when its capture can start as far as Authority goes (`bcdne`: now + days
  to save the missing cost for a why-4 pick, now for why 1 / 3, none for why 5 or a running capture); `aimod_denwait`
  (`rules/denwait.py`) reads the other members, and the `bkden` allowance `ip` adds production x the gap to the latest
  member. `bkden eta`: > 0 slack s, -1 another member has no estimate (spends nothing extra), -2 latest or alone
  (holds). Agent on: a reach- or power-bound member posts no estimate (100309's own case read -1). Read, no fix: the
  Qadwaz Annex cancels g2130 / g2526 were Defense (prio 10) outranking a 3-army Annex, relaunched. Check: `bkden eta`.
  Built (103) (722a5e9, unrun; extends aac24b5 / Built (83)): the foothold siege is bkcamp `ArmySiege` +
  `startOccupationAction`, so `cfire.py` never saw it (100309 Fremen on Arn-Al'nit g2665-3020: `footsg` `ni` 13-15 idle
  under Atreides' casts at `pr` 66 / 73, a capture due ~g2840 landed g3020, 0 `cfire` rows). One decision `aimod_cfdec`
  serves orders (`cfire src` order) and the campaign (`aimod_cfocc`, src camp, every muster pass); a waited block leaves
  every army beyond the CF_KEEP_N 3 nearest to vanilla's planner while one stays within 20 (the gauge falls only with no
  army in range); a drop ends the pick as `footalt` does. `footann` Success is the Annex action starting, not the
  capture. Check: `cfire src` camp rows, `footsg` `ni`
  falling with one army kept in range, a `pivot` followed by a pick elsewhere.
  Built (102) (0194b13, unrun; narrows Built (82)'s `kfbad`): killplan 100309 go 2 regrouped the whole go on one stack's
  `mtrd` (g2249, S 444k vs E 768k) while other stacks still walked, and the go's P_RALLY re-claim hid Fremen's 13-18 `gfar`
  armies from 42 Annex launches. `kfbad` now regroups only when no other member has sent armies this go without its own
  stamp (`kfbad keep` 1 / 0); the stamped member runs the muster's part; the re-claim skips armies `_arrive_gate` refuses.
  Check: `kfbad keep`, Annex `nolaunch` NoAvailableArmy for a `gofoot` member.
  Built (101) (bbb9094, unrun; extends 35d7d0c / Built (90) and 514ce0a / Built (89)): 100309 g2520-3089, the leader's last
  Hegemony source Marnit (`vheg pu1`/`pu3`, 1000+ from every member) was in no member's Annex or raid list: vanilla's
  `getSiegeableVillages` keeps only `isInSupplyRange` villages. `rules/hegsrc.py`: the `isInSupplyRange` wrapper (strat.py)
  says yes in a member's own `ascan` / `rscan` for a counted public slot of its plan leader at LATE_HEG; raid ranks it first
  (HS_RAID_W 0.02, a guess); Annex first, Pillage otherwise (Devastated aborts a Peaceful Annex). Victory: a rejected kill
  keeps its finish (`VK_EJ` / `VK_ET` / `VK_EH`); a later fresh reading above it aged by the days since, at leader Hegemony
  not lower, is held to it (`fin` 13 -> 31 -> 16 with no capture flipped level 1 -> 2 -> 1 g2670-2830). Check: `acand` /
  `raid` rows on `pu` villages for members at leader h >= 20k; no `bkill level` flip within ~150 g. Unverified: far
  villages may be unreconned (then not listed).
  Built (100) (271090d, unrun; overturns e2cc238's `defend` filter for Authority kinds only): Atreides (`aup` 7.4-12.6 vs
  `acand` 264-321) and Smugglers (`aup` 7.7) never built `Main_AdministrativeHall` (+30% Authority). Atreides' pair was NaN
  `esteer` why `defend` g849-2854 and its Plascrete sat at 32-428 while fifteen 150-Plascrete village buildings took every
  150 and the 500-Plascrete main picks waited at `bres` r 16; Smugglers' hall scored -1..1. `rules/authbuild.py`
  `auth-build`: any building whose data adds Authority production, while `trade.auth_bound`, scores max(vanilla, 0) +
  AUTHB_HEG_SCORE x the Authority gained over (days left - days to save its cost) in Hegemony (the UHQ's terms); while it
  stands, lower-scored pairs costing a resource it lacks are NaN (`ahold`). Check: `aauth`, `ahold`, a hall `bstart` within
  ~300 s, `aup` +30%.
  Built (99) (75c3986, unrun; keeps Built (89) 514ce0a and `annex_now`): killplan 100309 Smugglers pillaged the neutral
  Ara-Al'sud at Authority 113 vs Annex cost 149 (g730; `annex_now`'s 45 s window missed it); the cost read 298 to the end
  and the village was never annexed; Qadwaz / Ara-Al'sud again g2171-3015. Data: a Pillage gives 0 Hegemony
  (`VillagePillaged` 0) and ~1000 Solari (econ deltas). `rules/pillagecost.py` `pillage_dear` refuses a neutral Pillage
  when village Hegemony x cost / `acmin` beats loot / HEG_PRICE, for an Annex stock + production until the finish pays;
  Instill Fear / Illicit Methods owners, villages already `Pillaged`, the fear target, leader captures and the press are
  exempt. Wired at the raid launch gate (`dn_dear`) and siege gate 1e (`pn_dear`). Check: `raid skip why=pillcost` (au, c,
  lost, gain, d), the village annexed soon after.
  Built (98) (b8920ac, unrun; overturns 7e54758's tgap `rem <= 0 -> no tax` and 9b469fd's quest hold `rem <= 0 ->
  vanilla`): Fremen missed the g1500 tax (killplan 100309: `taxat` stk 305 cost 365; `snap` spi 405 -> 305, exactly a
  100-Spice Contraband Supply quest `CSW_*`, inferred: no row marks the completion). All 12 taxes in that log were paid
  0.3-1.4 s after `getNextContractDate`, and every reading dropped the tax in those seconds. `rules/taxreading.py` is now
  the one reserve reading (due and unpaid = rem 0 plus `late` s; `nextContract` moves the date on pay or miss); the trade
  gap, the incoming wrapper and the quest hold use it. Check: `qhold` rows with `late` > 0 or rem < 8 and `slack`; Fremen
  `taxat` ok 1 and `hadd` ImperialTaxPaid; `tin` why `tax` through the due time.
  Built (97) (3289c71, unrun; corrects Built (91)'s gate): killplan 100309, the first Built (91) run. `aimod_vsup` prices
  the walk against 0.7 x supply: `trippick` `cst` > `cap` in all 224 Fremen rows g600-2100, so `NotEnoughArmies` was the
  supply filter dropping every army (no army or CP shortage). Water rose 9 -> 41 (max supply 104 -> 245); the nearest
  villages needed ~270 (Tuo-Al'mah cst 188, Qadwaz 174), and the old floor `net water < 25` cut the push at max supply ~155.
  Now `note_reach_need` (rules/reachwater.py, in `aimod_vsupc`) keeps a faction's smallest failed-walk shortfall (maps
  `rneed` / `rnt`), and `reach_short` holds while it is within REACH_NEED_MS 180 (REACH_WAT gone). Not built: a cost-side
  lever (land near the targets makes the walk free; no row shows which action would claim it). Check: Fremen `rsteer`
  `req` 32 while `trippick` `cst` - `cap` is ~100 or less, no water push while only Yanit-class gaps (d 900) fail;
  `areach` n falls as `cap` passes the cheap candidates' `cst`.
  Built (92) (8182db9, unrun): Atreides sat at `aup` 7-10/day with Solari 25k, Influence 300-550 and Manpower 300 idle
  (`areach` MissingResources 10-237 g830-3880); Smugglers at cp 65 / cpf 0 g1080-3510 under a 202 Annex, no HighCommand.
  Nothing converts an idle resource into Authority (GENERAL "Authority sources and sinks"). The cap owner asks for
  HighCommand (Military Propaganda, +20% Authority while no faction fields more CP) at RR_P_AUTH 41 while
  `trade.auth_bound` holds. Check: `rsteer` `pick HighCommand` `req` 16 while au < `acand` cmin; `aup` +20% after.
  Built (93) (fc39f91, unrun): Imperial Propaganda (+30% Authority for 20 days to the vote winner, the only Authority
  resolution, listed in the first 7 councils only) was on one agenda in six (g600): Atreides cast 110 of 166 usable
  against the Smugglers' 194. Its Influence was 66-147 at councils 1-4 and idle (299-442) only at councils 5-6, which
  did not list it, so idle Influence had nothing to buy. `rules/councilprop.py`: an Authority-bound faction with no
  council objective backs its own candidacy through the Diplomatic Congresses sizing when rival reach + 1 votes <=
  0.3 x Authority/day x 20 x PROP_VOTES_PER_AUTH 6. No other resolution or charter turns Influence into Hegemony
  (TerritoryContest -> Built (96)). Check: `cnact` act
  `prop`, then `vote` obj `propaganda`, `cnr` wk = us, `aup` +30% for 20 days.
  Built (94) (b9faec3, unrun; overturns UHQ_RES_T / soft / near of 9c4f928, UHQ_LV_T of c387c04, the pay lift of
  3cd5420): Smugglers went 5 -> 19 Underworld HQs for ~875 of ~1100 Authority. g1317-1324 six installs took 255
  Authority (`footann` g1340 MissingResources by 186): Smugglers wrote no Annex scoring row g810-2530, so `acmin` was
  ~1700 s stale and the 120 s age gate let every install pass. `rules/uhq.py` weighs an install's 5 x (n+1) Authority
  against the Annex it delays (the foothold reading, else `acmin` at any age): it passes when the Authority left still
  covers it, or days left x UHQ_HEG_DAY 1 / cost >= village Hegemony / Annex cost (days from `vhfin0`). Row `uhqpass`
  (why 1 no reading / 2 payable / 3 HQ wins). Check: `uhqpass` why, `uhqres` / `uhqhold` `days` / `vhq` / `van`, HQs
  stop near 8-10 when <= 40 days remain, Annex count up.
  Built (95) (17faba5, unrun; refines e800bce): the silent Annex scoring of a kill campaign member (091121 Smugglers
  g810-2530; 100309 Smugglers g810-1680, Harkonnen g820-1950) is the denial hold: `bkden` drops every neutral
  candidate before `acand` is written. 091121: ~530 g a cost-bound save (why 4, au 72 -> 202 vs 205), ~800 g the save
  again after the HQ installs (Built 94), the rest the race reference. 100309 Smugglers: why 5 at au 116-160 with
  `footsg` n 0, `mskip` 11-13; `FOOT_IDLE` stamped only while au >= `ca`. The idle stamp now starts on why 5 at any
  stock and on a running capture with no army at its village; an army there or a why 4 pick clears it. A neutral
  Annex passes at cost <= stock above the need + the wait's production (`bkden` `ip`). Kept: the cost-bound hold; the
  race reference after a foothold (231522; at au 10-59 it only held Annexes dearer than DEN_CHEAP, none affordable).
  Check: `bkden` `ip` rising, `acand` rows in a why-5 wait; a why-4 save still drops; `footann` not later.
  Built (96) (704b7ad, unrun): TerritoryContest gives every faction 500 Hegemony per special region (a zone with
  `getSpecialHegemonyProduction` != 0) at the next council, whoever voted; logs show 0-3 regions (`hadd` src
  TerritoryContest, 223125 g1800 Atreides 3, Smugglers 1). Vanilla votes it by AI type only.
  `rules/councilterr.py`: a faction with no council objective compares its region count with the leader's (the
  strongest chaser's when it leads), backs yes when ahead and no when behind, at the cheapest sufficient margin within
  TERR_VOTES_PER_HEG 0.1 (a guess) x |diff| x 500 votes. Check: `cnact` act `terr`, `cnr` wk, `hadd` next council.
- Pushed 84e362b (checked): Built (45)-(65) and the tax probe. `082449` (killplan, 84e362b): Atreides won by hegemony
  g3751 (9.1 real min). The coalition took or devastated no Atreides village (no Liberate order at all) and stood down
  at g2500 (all three `bkill level 1 disrupt / deny`, `vplan mode finish rej kill` kd 62 vs `elr` 33 -> 4) with
  Arrakeen at 57% and 11-20 armies each, then annexed neutrals only. Atreides `ForcePeace` (g1430) kept Smugglers out to
  g1740; Fremen struck alone at g1370 (`kstrike why arrive`, M 663k vs D 1.17M). Atreides won on its 5th tax (29.7k at
  g3720); its gains after g900 were 5 neutral villages (Za-iel and Rabnah +1800 each, by Peaceful Annex); Fremen was
  closest (26.1k, own finish ~23 d). Findings: (a) -> Built (77); (b) -> Built (75); (c) -> Built (74); (d) forced peace: no defect (below); (e) -> Built (70).
  Live verdicts: confirmed (43), (47), (62), (65); unseen (44), (49), (50), (55), (59), (60). Contradicted, agents on
  each: (46) -> Built (71); (48) -> Built (68); (53) -> Built (67); (56) / (63) -> Built (73); (58) -> Built (80); (51) `rally race rem` 303-535: no defect shown (none of the three occupations completed, Ulval's rem did not fall over
  92 s: paused, so rem read short if anything; `_cap_rem` unchanged; check at the next capture's `end` row); (45) / (52) -> Built (69). (54), (57),
  (61) -> Built (75), (78), (79); (64) -> Built (82); strike 2's three columns
  -> Built (81).
  Built (71) (8c39832, unrun; overturns 46a8424's fixed pair): Built (46) never fired for Atreides (Water Sellers g1185,
  no `cdem`, first workshop `bstart` g3732 on a free slot) because its victims (Marketplace, MaintenanceCenter) were
  absent from its full villages (ResearchHub, DataCenter, MilitaryBase ...). `_passive_swap` now picks at run time among
  the present kinds the data fully prices (`econ.swap_kinds`: flat output of valued resources plus upkeep; trait /
  effect kinds never) the lowest live worth (`_res_value` x output x quirk factor - upkeep; Intel banks to CF_INTEL),
  and demolishes it only below the workshop's worth (HEG_PRICE 6, a guess, x `THegemony_BaseGain_Flat` 8 - upkeep).
  `cdem` logs k, v, w. Check: Atreides `cdem` v < w, then workshop `bstart` within ~120 g; no DataCenter `cdem` under
  500 Intel; Fremen / Harkonnen still `cdem` -> `bstart`.
  Built (70) (6ed5f51, unrun): the 10% CHOAM stake (`chbuy build m stake`, g900-996, Harkonnen free 20.9k -> 14.1k,
  Smugglers 14.6k -> 6.6k) during `vplan intervene` bought only Mercenaries + 2 Influence (`CMarket_Bonus_1`).
  Re-recruiting is Manpower-limited (infantry costs Manpower; median ~10 Solari per CP over 22 refills; `buyx` never
  MissingResources); the war's Solari is the kit, the deficit and elites / ops. A plain stake lot now keeps back
  CH_WAR_KIT_SOL 500 + CP cap x CH_WAR_CP_SOL 20 + the net deficit x the leader's days to finish while the plan stands
  on a non-CHOAM leader (`chbuy why war`, field `war`); route / bid / block keep the full budget. Check: `why war`,
  Harkonnen's Solari above ~8k through g2000. Smugglers' reserve is small at net +60, so its stake may still go.
  (d) forced peace (killplan 082449, Atreides on Smugglers g1430; 1c11801 docs only): unrefusable and unbreakable
  (`breakTreaty` Invalid on `ImproveRelations`), `dwar` at the first BK_T tick after the 300 s; the pack resupplied
  and recruited (478k -> 812k), `bcgo` 3 s after the war at hp 100. Idle g1521-1740: every neutral `raid skip annex`
  with Authority 74-105 short (`gfx wait`), sent to the Built (69) agent. Do not reopen without new rows.
  Built (69) (ad646ed, unrun; refines 2125d85): Harkonnen's neutral Pillages of Sand-fir (g2700, 11 armies, `weak`
  g2727) and Hal-Al'fir (g3040) went through the leader-forecast exception (`fcsoon`): Atreides' public forecast listed
  both (`c2` 2 / 3 d) with `lq` 0 and no Atreides Annex order g2500-3500, while Harkonnen had Authority 291-366 vs cost
  142-201. `_forecast_lands_soon` now needs a live public capture (`vhl*p`); a guess slot is ours to Annex. `raid start`
  logs `an` (Annex scan size) and `ak` (`okc` size); the scan gap -> Built (78). Check: no `raid start` on a neutral guess slot; `skip why annex`, then an Annex order.
  Built (68) (a575951, unrun; log only): no `cnact surp` in 082449 because Smugglers, at the Influence cap (200, obj
  none, `rv` 0) g2400-3240, read Standing 224 / 237 at councils 4-5 (`cnf sd`), under the 250 every non-Governor charter
  needs (Representative 350): no charter passed `isEligible`, and `emit_surplus_invest` left silently. It now logs the
  exit: `cnact` act `nosurp` why obj / keep / elig / gov / chosen / top / inc / cost / rival / refused, once per faction,
  council and reason (map `cnsk`), with `sd`, `ne`, `ks`, `sp`, `flr`, `orv`, `us`. Test trimmed to breakage. Check:
  `nosurp elig` with `sd` under 250 at the cap.
  Built (82) (9766b27, unrun; adds the floor Built (64) listed as its risk): stacks held at `mbal` `adj` 0-8 while
  melting (Fremen 15 -> 5 armies g1385-1435 for base 40000 -> 38428; Harkonnen 417k -> 302k g1892-1925 en route vs
  visible 405-431k). `st` = bal x ((tot + mext) / tot)^3.8 pools only our side, so 1-3 armies at the contact read 50-470x;
  (64)'s hold kept the fight whatever it read, and `kitend` (wave armies after the commit, 60 s), `kspent` (no base
  damage) and `kabort` (a pre-commit ring floor) never read it. `heal/marchtrade.py` reads the trade per warzone from the
  first reading of the fight: S = every march member's power, E = visible at-war power within MARCH_JOIN_R, base life.
  Bad = S lost MARCH_TRADE_LOSS 0.25 of its peak, more than E's share lost and more than the base damage pays
  (MARCH_TRADE_BASE 0.6 armies per 1% life, the kit bar, now one constant with BC_KS_TRADE): no raise / hold / call-in,
  `mbbad` stamp, row `mtrd`; phase.py `kfbad` ends the go into regroup (all marchers released together) on a member's
  stamp from this go under MARCH_BAD_T 20 s old. A good trade keeps the hold (plow-through at the base). Guesses: 0.25,
  20 s, MARCH_TRADE_GAP 30 s. Check: `mtrd` -> `kfbad` -> phase 2 -> 3 within 20 s of `lost%` >= 25 with `pay%` below;
  no `mtrd` while base life falls or `en%` > `lost%`; fewer `loss flee` / `emergency`. Unread: a regroup before the
  strike commit; one member's bad en-route fight regroups the whole go.
  Built (81) (44bbaac, unrun; leaves Built 62 / c75ce4e): strike 2 (g1906-1926): three columns from the north, east and
  south-east each met a standing defender group (Sha-dud 469k, Burval 471k, a patrol at (575,720)) ~180 from the ring
  at parity. `en` of `retreat` / `mbal` is visible at-war armies only, not cover (`_rt_pursuit`). `bkcamp/screen.py`
  fills the member's own faction's maps each pass (`bcsrb` zone -> the leader's village power: threat + cover x
  STRIKE_RATIO within BC_SCR_R 450 of the base, base zone exempt; `bcsrz` own go power; `bcsrd` ring zone; `bcsrt`, stale
  after 60 s). `aimod_route_scr(fac, from, to)` skips zones above that power; plain `aimod_route` is untouched for every
  other caller. `_arrive_gate` projects the screened walk first (`aimod_rlenws`), the plain one when the gate refuses
  it, and marks the army (`bcsrk`); the go's mover and its walk times (`aimod_rlenm`) follow the mark, so a screened
  route never becomes a `skip starved` hold. Row `bcamp kroute` per send (`nh`, `hmax`, `v`, `hx`, `hy`, `nb`, `pw`).
  Check: `nb` > 0 then `rhop` hops clear of `v`; no `strike start` at a village group before the due; no new `skip
  starved` / `refill`. Unread: the patrol round the base is unscreened; no hop bound beyond the gate.
  Built (80) (464f793, unrun; overturns 6b0cd8d's push and 2a347ba's idle floor; reverts 0a324b5's pace queue): the
  public finish models a competent faction. A public guess slot lands at its model day (walk + Authority wait + siege)
  with no lag, floor or spacing, several in parallel when the stock covers them (061533 Fadak / Alifiel overlapped); stock
  S = min(500, VH_STOCK_PRIOR 200 + income x days idle), 200 = upper quartile of the stock left after 37 purchases
  (median 99), chosen to read early. A swapped special village moves `fin` only by its own +1000 (the push flipped
  Atreides g2710 -> 2770 `fin` 34 -> 17, real 32.7). Atreides' idle Authority g2440-3010 was Built (73)'s bug, not a
  pace. Replay (own slots as stand-ins): Atreides g3140+ within ~5 d; Fremen g3380-3750 still 5-14 d late (it held 448).
  Check: close-out `vheg` `fin` vs (end g - g) / 30 from 20 d out, no step > 5 d off a tax / landing. Risk: a faction
  with a small real stock reads early.
  Built (79) (b719311, unrun; reorders siege step 4's fallback): Rabnah / Za-iel (+1800 each) went to Atreides'
  Peaceful Annex, which data `onlyForFactions` gives Atreides only, so no member of 082449 could answer it. No raid row:
  raid's list is vanilla's Pillage `getSiegeableVillages` (considerSupply, unreconned out; only Annex scans widen via
  `ascan`), and Rabnah was 700+ from every member's land; Fremen's Annex list had it (`acand` g2740, `space stuck` x8).
  Built: a member that holds the ability takes a neutral village in its plan leader's public slots (level >= 1,
  `_forecast_capture`) as the first Peaceful Annex candidate, from Authority above a fresh `bkden` need only; the engine
  refuses an occupied or Devastated village; a refused forecast village logs `pannex` `r` (vil / inf / zone / hop / den /
  ord / refusal). Unread: whether the engine lets a second capture start on a village under the leader's capture. Check
  (Atreides member, non-Atreides leader): `pannex` Success on a `pu1-3` village, `footgo` timing unchanged.
  Built (78) (be0812e, unrun; adds to ab70233 / 1841d70 / f50fa4e / ee57401): (1) Harkonnen's Annex scoring g2060-3230 did
  run: the kill-plan denial (`bkden rd 1`, need 280, `footx` why 4 then 5) dropped every neutral Annex (cost 142-201 >
  DEN_CHEAP x need and au - need < cost; gauge `Invalid` x54) until au - need reached the cost (Annex g3234); dropped
  villages are unscored, so `okc` / `aa` missed them and raid pillaged them. Raid now tests the candidate it is about to
  launch on with `capcontest.annex_now` directly (neutral, not press / fear target / live leader capture; `raid skip why
  annex` `au`). The denial hold stands (6c0e8e9, 221611). (2) Smugglers' pack idle g1521-1740 (`skip annex` on every village
  at au 78-107 vs cost 175-205): `_annex_soon` multiplied the per-DAY `getCachedResNetProd` by 45 s (= 45 days, +315); now
  x RAID_ANNEX_SOON / CAP_DAY (+10). Siege step 1e shares it. Check: no `raid start` on a payable reachable neutral;
  Smugglers short of Authority raid villages outside their next Annex choices. Live question: Authority idled 298-422
  under the denial hold while the foothold was power-bound (`footx` `eta` / `pb` / `pn`).
  Built (77) (f66efc1, unrun; adds to 3c4ed40 / ce3e699): the Arrakeen strike was dropped mid-fight when base life
  crossed VP_OBS_MIN 0.25 taken (g2500, 150-290 hp/s): the whole-history pace (35 d from the first damage g1430, two weak
  tries and their musters) replaced the prior, `kd` 29 -> 73 vs `elr` 41, `rej kill` -> disrupt (level 1) -> `_march_sweep`
  `bcmem release why go` for every fighting army. Now a strike committed on the base (phase 2) is priced from its live
  pace (`vplan mode strike`: life x days since commit / life taken since), held as `intervene` while under VP_LIVE_MIN 1%
  taken or under a Cease Fire on the base's zone (`cfhold` pivots); its own kspent / kabort / bad-trade rules end it.
  Between strikes: strikes needed at the last yield x (span + VP_REARM_S 570 s) + overdue days, when faster than the
  whole history (maps `vksc` / `vksh` / `vksl` / `vkse`). Run and finish read the same days. 082449 at g2550: ~30 d vs
  `elr` 32, so `intervene` and a re-arm. Check: no `vdec iv rej` / `bcmem release why go` during a `kstrike`; after the
  retreat `vplan intervene`, then a new `kstrike`. Unmeasured: VP_REARM_S (the phase timetable).
  Built (76) (ba36a91, unrun): the cap Influence's outlet under 250 Standing. A Non-aggression Pact is the only Influence
  use that moves Standing (+4 per council); `rules/standpact.py` `aimod_spact` (PK_STAND 7, lowest priority in
  `aimod_pdec`): an AI with a seat, Standing under SP_GOAL 250 and Influence above the surp floor proposes a Normal pact to
  the cheapest at-war faction that is not the plan's leader or a coalition member, a siege target or besieger, a
  war-intent faction (`pactkeep.war_intent`), one our offer waits on, FP_SKIP; none during a rally; at most SP_MAX 2 peace
  partners; sent only when Influence covers the quote + `spfl`. Not built: Influence sales (`_pick_give` already gives
  Influence above the reserve to a published Solari need). Test trimmed to breakage. Check: `pdec` truce why stand at the
  cap under 250, `cnf sd` +4 per council, `surp` at 250, no stand pact to the target, no war on a stand partner. Risk: a
  stand partner later a dmz / guard target (-100 Standing).
  Built (67) (7758832, unrun; extends Built 53 ec6d8bc): Fremen's Annex of Ulval (neutral until Atreides took it g435)
  fell to `fightb` b 0.04 at g380 and lost an army at g406; `sinc` first fired g436 because `_rt_sinc` skipped a village
  with no owner. A neutral village is now judged by the same forecast (SIEGE_INC_T, SIEGE_KEEP_BAR 0.75): a rival
  annexing it is on the forecast's side. The foothold capture (`footcap` g1125 H 388k = armies within BC_FF_R only;
  `sfc` theirs 526-666k, Atreides `rally` M 750k) now floors H at `aimod_owner_pw` (the launch gate's floor) + BC_FF_MIL.
  Check: a neutral-`tgt` `sinc` before the first `uleave`, none on neutral Annexes that end `Success`; `footcap` H near
  the owner's `rally` M. Risk: a neutral siege beside a strong third party leaves under fc 0.75.
- `221611` (killplan, 5930df2): HEALTH OK, Atreides won by hegemony g4339 (10.5 real min). Arrakeen (`bcp` life)
  40000 -> 30925 (Fremen strike g2235) -> 16255 (Smugglers `kstrike melt` g2995) -> 1593 (4%) at g3830, then flat to the
  end. Lost the kill: (1) piecemeal entry: the Fremen stack bled 100% -> 4-24% in the guns before any `kstrike`
  (g3593-3689), then Smugglers struck alone (ring 423k vs D 1.66M, Dg 633k) and died ~16 s of siege short; (2) no
  finisher at 4%: strike / `kabort` floors stayed 206-247k, `vplan mode close` never logged; (3) Atreides never cast
  Cease Fire on its base (held Gear Sabotage while 74% -> 41%; held MCeaseFire from g3610 at 30% -> 4%, no 2b row);
  (4) Harkonnen's 15 armies idle from g1550 (`skip why refill` d ~720, `footx why 4 nc 0`, ~317 `raid refuse`). Agents
  on all four. The report read a `skip` row's army hp as base life ("min 2%", "100% at the end"); fixed 916a755: the
  campaign series reads `bcp` `life` / `lifemax` (221611 now 100 -> 4%, min 3).
  Ring and finisher (07add1b, unrun): 221611 had 26 `in80` rows before any strike (d 55-79: ring point 100 from the base,
  on-point tolerance 45, guns 80) and Fremen stood on the ring ~20 s before Smugglers (flat CONTEST_SPD 6 walk plan).
  Now `BC_ARR_RING` 130, `BC_KS_SAFE` 125; a member's stack walk = its slowest army's route / `Unit.getSpeed` (clamp
  0.5-2 x CONTEST_SPD, a guess), so faster stacks leave later; the strike floor `kneed` (plateau / decide / timeout /
  `kabort` / growth) and the muster's `BC_GO_NEAR` bar scale with sqrt(life ratio) like the other bars (1ecb7bb), so a
  4% base asks ~0.2 x the old floor. Check: no `in80` before `kstrike`, `onring` `since` within ~10 s across members,
  `kstrike` not `kabort` below 10% life. Open: the defenders' armies still fight the ring (Da ~1M vs ring 350k).
  Cease Fire on the own base (ff3cc3d, unrun): in 221611 Cease Fire (500 Intel + 500 Solari, Landsraad 2) opened at 42
  Intel (100-Intel ops had eaten the start 1000; income ~0.15-0.3 / s), was bought only at g3600, and 2b then judged by
  the army forecast alone ("we win", aw 1.05M vs 0.86M) while the base lost ~100 hp/s. Now Atreides keeps CF_INTEL
  (data price) unless a Cease Fire is started or held (other Intel ops that would dip under it are dropped; Cease Fire,
  Assassination, Cell Search, base-kill kit, a plan member's Supply Drop kept); 2b samples the base's loss rate (OPS_CFB_WIN
  10 s) and casts when it empties the base within OPS_CFB_FALL 180 s (a guess) or the forecast is < OPS_CF_HOPE; a village
  cast no longer spends it while the base is losing life; row `opcfb` (l, H, fc, lpm, ttf). Check: `opbuy` intel >= 500
  once Cease Fire is a candidate, `ophold` MCeaseFire, `opcfb` ttf falling then `opcast why base`, base life flat 90 s;
  how many fewer other ops Atreides casts (the reserve's cost). Open: Harkonnen Toxic Vapors' Intel (no reserve: bought last).
  Stack reach (221e6fd, 46b2f0d, 12b58c4, unrun): Harkonnen's 15 armies sat at Hal-Al'fir (628 from Arrakeen) with
  `footx` why 4 nc 0 for ~2700 s. Facts: drain 50 / day (0.28 per unit at ~6 u/s), fight drain ratio 1, at 0 supply an
  army loses up to its max health per day, max supply is per faction (Harkonnen 125 -> 250), so the base refill skip
  was right and a village hop is the only reach. `muster.py`: step / foothold radius = max(BC_STEP_R 450, (max supply -
  BC_VIL_ARR 67) / SUP_U); a village target is gated on arriving with BC_VIL_ARR left (not the base fight's 0.5 x max);
  at-war non-leader villages rank last (BC_THIRD_KEY; did not fire here: Fremen / Smugglers were Peace partners from
  g1601); the denial reading (`bkden`) also holds on why 5 (power-bound, here Atreides' home army 564-802k near
  Tuo-Al'mah, not our own claims), at the cheapest cost: a Tuoin Annex ordered g2772 had taken 131 Authority from the
  capture. Check: `footx` nc > 0 for far members, `footann` on a step, no stack dry on arrival, `bkden` through why 5
  rows. Open: Tab-lab 468 / Za-iel 462 marginal at Harkonnen's 230 max supply.
  Untargetable candidate wait (759bb7d, unrun): g2130-2730 Tuo-Al'mah was Just Freed (Fremen's Liberate) while Harkonnen
  sat at the 500 Authority cap, then a far Qadlulah Annex (g2649) took 215. Village traits with `Untargetable`: Devastated,
  Freed, FreedforAll, Taxed, NukeDevastated, Abandonned, RenegadeControl; `TraitsManager.getAppEndTime` is null for a
  permanent application. `muster._untarget_left`: with nc 0 and a temporarily blocked candidate whose block ends within
  DEN_SAVE_FRAC of the leader's finish days, the denial reading posts at its cost. Check: `footx` `up` / `ul`, `bkden`
  while `ub` > 0, no far neutral Annex charge in the window.
  Pacts we keep (c00386c, ce85588, unrun): the 4 s ForcePeace in 221611 (Atreides on Smugglers g3210) was our own
  `focus.build_focus`: 0.05 s after the peace it released army 54026 with an ArmySiege on Arrakeen, the hit was treason
  (`Faction.onHostileAction` -> War g3214, no `dwar`). The release siege now needs a neutral, own or at-war owner.
  `dsend` `tc` is the ImproveRelations quote, not a charge: an agreement costs 10 Authority plus 10% Authority
  production per party while active. `rules/pactkeep.py` `war_intent` (our live war proposal on the pair, or the WAR
  wake record): no agreement offered (`tdec` why war) or accepted (`tin` refuse why war) from a faction we hold a war
  decision on. Check: no `dact` ArmySiege on a Peace partner's structure, ForcePeace `dtend` age ~300 s, the war rows.
  The other order builders: the treason guard below.
  Diplomatic Congresses judged per candidate (01b1003, unrun): pivot4 g3002 nobody voted (the gate needed a named leader)
  and Harkonnen won 29-28 on Minor Houses' votes, truce with the three at war with it; killplan 221611 g3002 Fremen paid
  190 of 208 to back itself (the open-ballot pick, e4ffaa8), ending its own war on Atreides (re-declared 36 s later).
  Engine: `Faction_ForceTruce` ends every war of the winner (`HEffect.fireEffect`). Now every AI with no council objective
  scores each candidate by the wars its win ends (`rules/cgwar.py` `aimod_cgwar`: keep a plan war, a siege we hold or a
  war we out-power; end one where we are besieged or out-powered; a coalition war on our plan target counts too) and
  casts the cheapest sufficient ballot against a worse rival that can reach votes, within free votes + Influence above
  the reserves. Row `cnact` obj diplomatic_congresses `ag` / `fl` / `cgs` / `cgr` / `ch` / `want`. Check: nobody backs a
  winner that ends its own plan war; `ag 3` (nothing at stake) not the norm.
  Council Influence discipline (6214920, unrun; `rules/councilsteer.py`): pivot4 C1-C7 paid whole stocks on vanilla
  ballots (C1: 930 lost), C7 g4201 took 210 / 230 / 70 after Fremen was publicly Governor-eligible (g4149), the C8
  Governor deny held by 3 with the first voter paying 190 / 190 while Atreides kept 176 and its 100 income votes. Now:
  `watch` reserve (`cnres` only) against a publicly eligible rival (`cnfin`): its usable votes less our income; a deny
  margin our ballot cannot cover casts only the income votes (`fl free`; replaces df1c106 / 7fd46cf all-in), the next
  denier pays the rest; `lost` zeroes a paid vanilla ballot the open ballot already decides against; `block` outbids the
  Governor charter on the best other eligible charter (score + 1, one click / pass) when cheaper than the ballot.
  Check (pivot4 rerun): `cnobj watch`, `cnact` `fl free` / `lost` / `block`, C8 `sd` vs `ld`. Open: `lost` compares raw
  votes (vote factors 1104 / 1105 / 1142 unverified); councils with no eligible rival keep the first voter's ballot.
  pivot4 `234745` (2810779): Harkonnen the only eligible; the deniers' `block` clicks kept DuneGovernor off C1-C5 (the
  Governor 1-8 points behind the best other charter at each `soon`; Influence Atr 790 / Smu 435 / Fre 440, Harkonnen 570);
  elected C6 g3602 (890 vs 158); match cut ~490 s before the tenure win. `fl free` right at C6 (usable 871 < 890, vanilla
  ballots 120 / 100 / 250 refunded); no whole stocks on vanilla ballots; `lost` never fired. Built (83381a1, unrun):
  the `block` gate reads the coalition's reach (`councilsteer.emit_reach`: the deniers' clicks at the yield falling one
  day per daily pass must reach the target before the deadline, re-judged each pass; `block` `cap`; replaces the
  own-stock gate, so Atreides joins) after Smugglers / Fremen sank ~205 at C6 (349 of 464); rows `cnpay` (Influence /
  Authority around `closeVotes`, `pi`) and `cnact zero`. Atreides' -144 Influence at C6 was not the count (`pi` 0; its
  CHOAMNegotiations / LossOfRights ballots had been zeroed by our deny wrapper's room loop, 6137e0c); Authority fell 500
  -> 66 in the same 30 s: a peaceful annex of Tuo-Al'mah (inferred: village 674 neutral until g3759), let through by
  `pannex-gate` once the deny reserve ended with the council. Atreides `inel` after WaterSellerUnion is the engine's
  truth (Standing 300-360 < 450). Room loop (a80d885, unrun; changes 6137e0c, whose evidence was a design note only):
  `councilsteer.emit_shed` drops other paid ballots only as far as the objective's ballot needs room, then until the
  kept ones fit stock minus reserve (war / break chests only when the Governor ballot is `fl free`), losing ballots
  first; C6 would have kept Atreides' winning CHOAMNegotiations ballot. Check: `cnact zero` `fl room` / `fit` only where
  needed; `cnr` winners vs `cnasm` leaders. No `vheg` rows is by design
  (Hegemony victory off: `vplan` `en` 4, bkill skips `emit_heg_finish`; no trap rows; readers treat absent as none).
  Tooling (520385f): namecheck `reg_rebinds` flags a register name rebound by a `for` / `with` / `except` target or a
  non-register assignment and read after (cf4f37e's `for k in range(3)` in `build_raid` turned the launch loop's counter
  into register 2: bcheck `Int void`, fixed 8bfc0c0); bcheck type issues now name the rule and source line.
  c84cea9 / 572b445: it also flags a register name read, then rebound to another kind of register (another `fb.reg`
  type, helper or builder method) and read again (retreat.py's `nsn` f64 count rebound to the army array length; bcheck
  Add / SDiv i32 vs f64, fixed 3818240). `_f` / `_i` / `_nul` / `_arr` / `_nan` / `_age` count as bindings; a deliberate
  reuse takes `# reg-rebind: why` on its line; 12 distinct-value rebinds renamed. A wrong same-kind rebind is not caught.
  Size splits (f8dd51a, no behavior change): raid.py's launch pass and `_behind` -> raidlaunch.py (`raid_launch`, the
  body byte-identical, its locals passed in); council.py's objective / reserve helpers -> councilobj.py.
  Hegemony threat picture (b303022, 01abc23, unrun): choamcouncil 223720 Fremen won g1566 by an Annex (order g1451,
  Action ~g1491) while every `vheg` read it 19 days out (c1-c3 from the nearest villages), and Atreides' `c2` 5 -> 3 had
  no order behind it. Now two pictures in `victory.py`: the published `fin` / `bkd` (vplan, leader, coalition, raids)
  reads public state only: running Annex occupations (`getOccupierFaction`, kind, `getOccupationActionProgress`) and
  nearest-village guesses + VH_GUESS_LAG 6 days (one match's order cadence); a faction's own orders feed only its own
  `fr` / `vhs` / annex focus. The leader hold is min(LEAD_CONFIRM, (days - IMMINENT_D) x 30 s); coalition truces skip a
  faction whose finish is within IMMINENT_D or no later than the leader's. `vheg` `lv` / `lq` / `fr`. Check: `lq` > 0
  only during an occupation, `bkill act leader` the next pass. Guesses (d752092): Fremen's slots read 40/19/38 from the
  Authority wait on the three costly enemy villages nearest its base, while it took neutral Rab-mur (cost ~148 < stock
  173, 3.6 days walk + siege, 3.8 real). Now each slot is the village landing soonest (nearest army's walk + siege);
  the Authority term is in the own picture only (a rival's Authority is intel-gated: `SpyManager.canSeeInformation`);
  lag VH_GUESS_LAG_WIN 3 days when the capture reaches 30k (one sample), 6 otherwise. Check: Fremen-type `vheg` c1 = that
  village's days, `fin` = `fr` + ~3. Open: no vision gate on the occupation or army-position reads; per-pass cost of the
  army-distance loop unmeasured.
  Worked: coalition truce g1601, `peace refuse why leader`, `sphold`, `esteer why defend` with `bdone Main_Command`
  g2983 (cp 45 -> 55), no gather off own ground, `divert` / `bcmem` / `fgrp` as intended. Small: Fremen won the
  Diplomatic Congresses for itself (190 Influence; 36 s Peace with Atreides, broken by Fremen); Atreides ForcePeace
  on Smugglers (100 Influence) lasted 4 s. `stay why home` 0 (unexercised).
- No behavior switches (user, 2026-12-16): a change is the behavior, a live match judges it, git reverts it. Only
  `VANILLA_FACTIONS` stays as config.
- `173548` (killplan, 7df2bed): HEALTH OK, 0 traps, win row at 12.4 real min. Atreides named g1440; the first strike
  landed (`kstrike` plateau g3475, melt g3755, 5 `wave`s, Arrakeen 99 -> 29 g3435-4065, the deepest yet), then no
  strike for ~1000 s; Atreides held at 27.9-29.3k from g3000, but Fremen (a member) overtook it g4680 and won by
  hegemony g5250 while the leader stayed Atreides until g5120. Phase 0 lasted g1440-2860. Passed and deleted: the
  full-village ban, `hadd` tax 1000 / 1200, Mass `n80` (max 10) and `take` (neutral only), Harkonnen `wfail
  InsufficientSupply` (0). Agents on: the second strike, the leader handoff, Pm, leader-village raids, the foothold stall.
- `161849` (killplan, 74148a1): HEALTH OK, 0 traps, ended on the `win` row (11.3 real min). Atreides won by hegemony
  g4239 (24.3k at g2400). Arrakeen hp 99 all game: no wave, members in phase 0 g850-2390 with P 1.7M > D 1.2M but
  M <= 0.6M, Pm <= 0.28M (`skip refill` Smugglers 232). Harkonnen / Smugglers placed no order on an Atreides village in
  3400 s; Fremen 3. Agents on both. Passed and deleted: leader kept at level 2 g850-4239, leader named g850 (no
  re-crown), `footcap` -> `footgo` in 15-90 s, `vheg fin` 54 -> 27 d tracked the
  g4239 finish, Diplomatic Congresses won by a member (Smugglers, one War -> Peace pair), no ForcePeace `dsend r 16`.
- `134810`: HEALTH OK, 0 traps. Strategic plan steps 1-3 and 5-9 are built; the
  strategy / diplomacy / trade / adviser / assassination / denial work merged after d3955c2 has never run live.
- `151125`: HEALTH ERROR, `tradegoods.build_trade_goods` Access violation x125 (`compareGoals`' `ret` is a
  `Virtual[prodGoal, stockGoal]`, `_goal` passed a bare dynobj; fixed `ToVirtual`, 1f92484). Memory: 134810 and 151125 both settle at ~+380-410 MB per game hour fitted from g900 (the old +175 / +547 were
  last-minus-first rates off the load sample; `mod log` now prints a least-squares slope, aab7f8e). Whether that is the
  game: an equal-length vanilla4quiet killplan against the current build. Atreides won by hegemony g4987 with its base at 18% (~600 s
  short); Fremen liberated Ulval, Arn-Al'nit, Sha-dud. Agents on: the base damage gap g2640-g4065, the ~1400 s from
  coalition to go. CHOAM stake (c191387, unrun): the data puts +15% army power at the 30% level
  (`CMarket_Bonus_2`) and only Mercenaries + 2 Influence at 10%; Smugglers / Harkonnen spent 17.8k / 5.2k of 24.7k /
  12.9k Solari above 10% on a 30% target the pool never allowed, with Smugglers' plan at `need kit` and Solari at the
  400 floor. Now stake mode (not Corrino) aims at 10%, and at 30% only when the whole block is open, under `CH_STAKE_PX`
  and paid; `shares_no_route` counts only lots above 10%. Check: `chbuy m stake` `bp1` plateaus ~1000; Smugglers' Solari
  above 400 after g1224 going to units. Unverified: the bonus-to-level order.
- Weakest part: armies. No AI has killed an enemy base; Atreides still wins by hegemony (g3002 in 132825, g3973 in
  134810, g4501 in 125641, g4987 in 151125, g4239 in 161849). 134810 sieges: Liberate 0 of 5 (28 of 198 before), Pillage 17 of 22, Annex 30 of 36.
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
