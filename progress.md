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
1. Run the unseen batch (scenarios below): `killplan` after the agents above (`footx` / `opz` / `keepact` were not
   exercised in 151125), `pivot4` / `pivot4-b`, `choamcouncil`, `spiceshort` / `spicenone`, `assassim`, `diplocase`, `govhold`, a
   fast8 with a goal request. One match each, one at a time.
   Scenario fixes (93721ee): pivot4's L-macro `charter CouncilSpeaker Harkonnen` never applied (Harkonnen `el` 0 g0-4840,
   Standing 450 with no +20, no +2000 Solari; govlead's L `charter` applied: Solari +2000 g270-300, `cnest` el 1 g300;
   the archive cannot tell a lost press from an effectless line); the wars and grant are in P now
   (driver-confirmed, re-pressed), `lateMinutes` 0, `mod match 9`; `pilotcheck` row `scenario charter grant` must read
   ok, else probe the `charter` console path (govlead / govhold keep `charter` in L: check their rows too).
   choamcouncil-nomil `lateMinutes` 6 (its wars began g480). choamcouncil `233212` (3f11def, grant 15000): L confirmed
   (driver 'L confirmed', all 4 lines); leader h 27284 at g1800, win g2413 (2 taxes + 3 Annexes: Sha-dud g1584,
   Birnin g2286, Tab-Al'nun g2412); `cnv` / `cnasm` at g1800 is the council check (`cnact` logs only objective
   actions, none on that agenda). Fremen read 3900 at g1350 (seed variance vs the `_doc`'s 8.8k). Leader named g1630
   (lead 2060 < LEAD_HEG, `fin` ratio 0.73 until the g1501 tax + Sha-dud). Findings: the coalition did nothing for
   783 s (`vplan disrupt`, `rej kill`, `rch` -1, `bkpress` front / soft 0, no `bkden` / `bklv` rows) while Atreides
   took two neutrals next to its base; Fremen re-ordered the Annex of Rab-mur 3x (`wfail InsufficientSupply` 84 vs 99)
   at its 500 Authority cap; Harkonnen paid no tax at g2251 (Solari 855 -> 250). Agents on: the Rab-mur repeat, the
   missed tax. Coalition inaction causes: plan level 1 (`disrupt`, kill rejected kd 672) and the annex village steer /
   denial reading are level 2 only (`annex/scoring.py` `lvi < 2`), so no `bklv` / `bkden` rows; `bkpress` `ay` 0, `as`
   = `ar`, `am` 0 (no army passes `raidsup`; nearest leader village 231 / 494 / 687 from each member's land); Fremen's
   Ulval pick refused by `sfc` (413k vs 736k, right), Alifin zeroed by valuation (`vs` 0); the `ArmyFight` orders were
   local fights on ownerless raiders. Built (cf4f37e, unrun): `raid.py` ranks the leader's forecast neutral captures
   (`vhu1`-`vhu3`) CAP_RAID_W 0.5 x nearer for level >= 1 members (Pillage = Devastated, Untargetable 20 d, so the
   leader cannot siege it). Built (d0fa2f7, unrun): the level-1 village steer opened (`lvi < 1`; denial / race /
   foothold stay level 2); `valuation.py` skips the SPICE_ANY spice subtractions on the plan leader's villages (Fremen's
   Alifin / Tuo-Al'mah / Aegnih fell to ANNEX_FLOOR). Rab-mur repeat: the Annex needed a worm ride (ld 348, max supply
   84), the engine refused the thumper slots, UNREACH_T / `wbadf` lapsed every 300 s; `annex/scoring.py` now keeps a
   supply memory (`sfv` / `sfl` / `sfs`, row `space why supply`): a target whose last order died in Waiting of
   InsufficientSupply is out until its land distance falls or our best max supply rises; SUP_BLOCK deleted. Worm slots
   (95dc133, unrun): the engine's thumper flood runs on `world.pathGrid` (`worldFindNearest`), the replay flooded the
   faction grid (smaller, thumper point deep on our land) and passed Rab-mur's slots; `_ride_slots` floods the world grid
   now (REVERSING corrected). Arn-Al'nit (49 `space why stuck`): vanilla's idle selection at `requiredPowerBalance` 1.25
   found none, the all-armies simulation 2, so NotEnoughArmies; row `nolaunch` (f, k, tgt, r) logs the gauge-end reason
   on the no-order path. Open (needs rows): why the idle selection was empty. Check: `wplan why slots` instead of
   `wstall InvalidThumperSlots` on far Fremen Annexes; `nolaunch` r with armies in Resupply / Patrol; `raid` start on a `vhu` village; `bklv` rows at level 1; `space why supply`, one `wfail` per
   change; Fremen `acand` on Atreides spice villages `s` > 0.
   Spice tax (680bdaa net production in `tgap`, c6fadd9 `spice-hold`): confirmed live in choamcouncil `003120`
   (61c38ed): 12 of 12 `tpay ok 1`; Harkonnen's `spxhold` fired 14x (g1784 / g1845 tr 0 -> want 100, the 233212
   failure mode). Open: the -270 Spice / +2.2k Solari event at g1903-1920 of 233212 (no row, no stock-sale path found).
   Choamcouncil `003120` (61c38ed, Atreides win g2635 by the Sha-dud Annex; Fremen at 29522 would have won at the
   g3001 tax): no tax missed, no Pillage of a leader village, `wstall InvalidThumperSlots` 0 (95dc133 holds); `bklv`
   ran but scored nothing (leader villages out of supply reach); 83381a1 `block` / `zero` never fired (no Governor
   objective here). Agents on: Harkonnen (225-372 Authority g1440-2074, one Annex) and Smugglers (188-235 until g2135)
   annexing once or twice while Harkonnen Pillaged neutral Qadlulah / Qadwaz with 5-6 armies (`pick` sim sel 2-6, no
   order; `nolaunch` NoAvailableArmy / NotEnoughArmies); ~600 Influence paid on Landsraad ballots already decided (C3,
   C4: all four on one side); `vheg` reading Atreides' running Sha-dud capture 77-79 d away (it landed in < 2 d).
   Live only: Atreides Sha-dud `nolaunch` NotEnoughArmies g2420-2478 (~75 s, the idle-selection item above).
   Ballot surplus built (ea8081c, unrun): `councilsteer.emit_surplus_cut` (act `cut`, after `lost`): a paid vanilla
   ballot on a yes/no resolution is cut to the smallest step that still beats the reach (best other choice + every
   uncommitted faction's `getFactionVotesLeft` + 9 + CN_CUT_MARGIN 10), never below the free votes; Influence is
   charged only in `closeVotes`, so a cut needs no refund. Early voters see the whole field uncommitted and keep their
   ballot. Check: `cnact cut` (`n`, `want`, `ld`, `sd`), outcomes unchanged, late voters' `cnpay` `pi` vs 61c38ed.
   Open: Governor / Diplomatic Congresses ballots not cut; whether CN_CUT_MARGIN covers the vote-scaling attributes
   1104 / 1105 / 1142.
   Running-capture forecast (ec8e589, unrun): the 77-79 d read on Sha-dud was the overdue clock, not the walk or the
   Authority wait: c grew 1 d/d from a stale `vhdue` entry of g~210 (guess-era, 155b9e6; e410e70 already removed that
   source). A cancelled executing order still left the entry, so `vhseen` (90 s) restarts the clock when a capture was
   not seen executing; `vheg` `ck` / `ua` = the own slots whose day the clock / the unpaid Authority wait decided.
   Check: a re-ordered capture reads walk + siege with `ck` 0; `ua` set only while Authority is below the cost.
   Annex vs neutral Pillage (ee57401, unrun): Harkonnen's Qadlulah (g1490) / Qadwaz (g1650) Pillages took 6 armies
   each while Tuoin / Qadram were paid (`nolaunch` NoAvailableArmy / NotEnoughArmies g1506-1609): raid.py kept the top
   RAID_KEEP Annex choices off its list but never asked if one was paid. Now `capcontest.annex_afford`: a neutral
   village is a skip, why `annex`, while a neutral Annex choice is paid (leader forecast captures, the fear target and
   enemy villages stay); `raid` start gains `aa`. Row `nlarm` (annex/scoring.py): units per order kind (`ms` `mf` `df`
   `rs` `pt` `dc` `ot`) at each orderless siege launch. Open (live): g1731-2074 had no siege order at all, `pick` cand
   0 sel 0 with sim sel 3-6 (the idle query: life >= 0.9, supply >= 0.9, no order of priority >= 3): read `nlarm`;
   Smugglers' Ye-kus `nolaunch` not read. Check: `raid skip why annex`, neutral `raid start` `aa` 0, `nlarm`.
   L press confirmed by its lines (655f10d, unrun): `h2d.Console.runCommand` trace rows (`call` fn Console.runCommand,
   `a1` the line), `match.ps1` re-presses L when none of its lines ran (WARN on a partial run: a grant would double),
   `launch.match.driver_log` keeps the driver's lines, pilotcheck row `scenario L macro lines`. Check on the next
   govlead / pivot4: driver 'console trace on' and 'L confirmed'; L rows all present with `cnest` el 0 means the
   `charter` line itself has no effect there.
   Reports (bc5b989, 005ea1c): the push / ledger judge each row against the consensus `bkill act leader` in force (the
   winner only as a labelled hindsight fallback); a siege cancel by `tcan` w 5-7 or a `dstop` from raid / drain / disc /
   ops is no bad action; tax times, scenario name and the `%`-scaled keys (`d`, `grem`, `cv`, `hp`, `age`, `pc`: the
   logger strips `%`) are read as logged; a ForcePeace is never the target's `truce_with_leader`.
   Treason guard (526f3ed, ef3db96, unrun): `Faction.onHostileAction` turns any hostile act on a target whose
   `get_diplomaticOwner` is not at War into treason (Peace -> War, Traitor, the victim's unit gift); the owner is the
   Fremen player for a neutral sietch (null without one) and the village owner for militia; no order path checked it.
   Now `commands._do_on`, micro's Attack, `checkActionOrder`'s doActions (`army.build_treason_action`) and
   `build_order_war` refuse it; `checkActionOrder`'s entry cancels such an order (`_treason_order_end`, armies freed);
   muster skips, raze releases (`bcmem` why treason) and guards the Raze start. Check: `dtru` src micro / doact / order /
   orderend, `dact` why treason, no `dstat` War without `dwar`, a ForcePeace under a siege ends it with a `dstop`.
2. Base kill, `134810` (hp 99 -> 48 over g3030-3970, no regen). Causes: our council voted Harkonnen the Diplomatic
   Congresses winner at g3001, so its forced truce took it out of the war until g3320; Fremen struck alone 3 times
   (the bar read the strongest single M while 179k of allies were arriving); waves rot out after ~40 s and take 150-190 s
   to return (base under fire ~450 of 1000 s); Smugglers never came: its nearest no-drain ground is ~780 from Arrakeen,
   the walk costs more supply than its armies carry (`skip refill` 145; Pm and dispatch agree, `pmx` p / pm are coalition
   totals), no foothold: a UHQ zone is never no-drain ground (`alliedZones` needs attribute 1320, which nothing in the data grants; HQs stood 107-326 from Arrakeen), and the Annex foothold lacks Authority (17 HQs took ~680 while the Annex cost 175-230 at ~7 a day). Built, unrun (7485895, 8467176): the UHQ lead pay deleted; `uhqhold` (an HQ waits for a fresh denial reading's cost), `footx` `cm` / `sv` / `den`. Open (live): does the denial reading post for Smugglers (`footx` `den`; all logs predate 6c0e8e9; the 134810 projection fails after ~g2700). Built, unrun: the go waits for arrivals (`ks_bw`,
   0baa899); a member at peace with the target holds its staged armies (`bcamp nowar` `n` / `s`, fd5a8e9); P / Pm =
   own armies + fresh partner posts (`bcpo` / `bcpq`), M by army position, `pmx` `po` / `pmo`; `rot` `hp0%`; `vd` on
   campaign rows. Supply Drop `opveto` is vanilla's own attempt (by design). Kill close (`vplan mode close`,
   `VP_CLOSE` 0.25 guess), anvil (`bcamp act anvil`, `BC_ANV_NL` 2 guess; needs a real home-army absence) and reach
   posts (`bcrr`; `vplan rch` / `ru` mark the `kd` forecast unreliable, never change the level) built 0608494 /
   f2c6cb4, unrun; `_kit_held` counts a started Defense Breaches. Commit bar kept on the strongest arrival-tested M
   (a sum rises for members that never arrive, 122247 `skip busy`); `Ms` on `kstrike` / `gather` / `kabort` shows
   what a sum would ask.
3. Fix the rows-contradict items below (Open: seen live and wrong).
4. A winnable campaign strike, the step 4 release gate (`STRATEGIC-PLANS.md`), then a human-vs-AI match.

## Open: seen live and wrong (rows contradict the fix)

- Killplan `071904` (210e9ee): Atreides Hegemony win g2925 (6.6 real min; macro 12000 vs 8000, Peaceful Annex of
  Birnin g2008 / Yanit g2770 gave the last 1600); the three at peace took no Atreides village all match (all 30 Annex
  Success neutral). Passed: (36) level-1 footholds, (37) `afocus heg` + PA on slot villages, (39)(1) `tsettle src 1`,
  8161935. Not exercised: (31), (33), (39)(2), (40), (41)(2), Cease Fire (no Diplomatic Congresses ballot). Deny path
  read (d1b273c): no joint attack is right (`bkpress` jn = jp = 0): Smugglers (`ns` = `nr`, `sd` 292, `am` 0) and
  Harkonnen (`sd` 365-494) reach no Atreides village; Fremen alone reads weak at Ulval (466k vs 726-806k) and its foothold
  bar `pn` 440-577k beat its free 0-256k (`footx` why 5). Smugglers is Authority-bound by income (~7 / day to `cm` 179 at
  g2695). Harkonnen's 13 armies on Zay-dak are the foothold pack (`footgo` `step true`). Built (d1b273c, unrun): `raid
  refuse why ready` adds `nf` fighting / `nl` low life / `nk` claimed (Harkonnen `n` 0 of `nr` 4-14 with `ns` / `nh` 0
  for ~700 g). Check: which of the three dominates for Harkonnen. Fremen's `footx` `den` 0 at g2495-2555 (so it
  spent 116 Authority on neutral Kul-Al'nin at g2521 and had no foothold Authority to the end): the leader's REAL_ETA
  (`elr`) fell 18 -> 4 d at g2490 with `vheg fin` 17 -> 5 (real ~14 d), under DEN_MIN_D 10, so muster dropped DENY / CHAIN.
  The reading and the scorer agree; the input was the finish estimate Built (58) fixes. `footx` gains `eta` (3b137d8).
  Check: `den` vs `eta` while the real finish is 10+ d.
  Missed tax (071904 Fremen g2250, 020953 / 223125 / 023737): the probe (`taxat` / `taxpre`, 011e942) read it in 082449:
  a real shortfall. The cost is fixed within a period (`Contract.nextContract` sets `currentProdTax` = 0.3 x the harvest of
  the period just ended; w 0 / w 1 / `taxat` read the same cost; it grows only tax to tax: Fremen 341 -> 702 -> 731 -> 856).
  Harkonnen g2250 stock 583 vs 584: the `spice-hold` margin (da2e76b, SPX_MARGIN 10 % of the gap) was ~1 Spice at gap 10.
  Built (66) (7a27458, unrun; overturns da2e76b's margin): `build_spice_hold` keeps to vanilla's own target `cost x
  storedSpiceMultiplier - stock` (at least the gap), capped at 1; SPX_MARGIN gone; `spxhold` gains `buf`. Check: `taxpre`
  w 1 `stk` >= `cost`, `taxat` `has` 1.
  Built (75) (d83778f, unrun; narrows f3e8364 / 2125d85): (1) members read the leader's forecast slots from the PUBLIC
  maps (`capcontest.public_slot_uid`: `vhu*p` while `vhc*p` lands within the published `bkdh` + CAP_PUB_SLACK_D 1 d), not
  its own slots plus the own verdict `vhs` (against its own `fr` 3-5 d vs the published `fin` 10-22 d: 18 of 60 slots read
  late, Hal-Al'fir g2980 `skip race` while in `u2` / `pu2`); feeds raid's race skip and ranking, siege 1e, pressready and
  the `DEN_CAP_W` Annex contest. (2) Once `footgo` is out, an army already off our land is not refused on walk supply
  while the way on is no longer than the way back (`_village_leg` `walker`; Harkonnen's Rabnah `footgo` g2770 10 armies,
  then `mskip gs 7 n 0` g2800, same g3425; `mskip` gains `sp`). Kept: `bkden rd 1` (904bc85 / 6c0e8e9 / 221611); the
  g3040 Hal-Al'fir Pillage cancel (a prio-10 Defense at home). Check: `mskip` `sp`, an order on `pu` villages after
  `footgo`, no `skip race` on a public-slot village. Rabnah -> Built (79).
  Built (74) (3b156b5, unrun; narrows c75ce4e's fixed due): strike 1 (g1370) sent Fremen's 2 armies (197k vs Da 400k,
  floor 120k) in alone by `kstrike why arrive`: `kdue` 1255 was fixed by the first pass with a walk while Fremen (foothold
  hold) and Smugglers' 16 armies (`gofoot`) first left at g1340, so `gr_ar` read Smugglers unable to land by kdue +
  BC_KS_GATHER_MAX (`arr` 0). A member's first send of a go landing later than `kdue` by at most BC_KS_SLIP_MAX
  (= BC_FF_GO_T 180 s) moves `kdue` / `bcgdu` to its landing (go.py `ad_set`); the ring floor is unchanged. Check:
  `kstrike arrive` `nm` = the members that left; `kdue` moves once per late member. Strike 2 (g1906-1926): columns from
  stagings 250+ apart met separate defender groups 6-26 s before the due; Built (64)'s hold kept (g1953-1989 `en` 502k ->
  353k vs Fremen's like loss: 1:1 wear-down). The columns' routes -> Built (81).
  Built (73) (f540e51, unrun; data patch): Atreides' Peaceful Annex refused `MissingResources([])` at Authority 435-500
  (g2438-2760, g3100-3710, 22-24 idle armies). An empty list = the stock covers the cost and the AI's own reserve blocks:
  the ability tests `AIController.hasResources(cost, prio 0)` (every reservation counts), and vanilla `AIMilitary.tryAction`
  adds 0.2 x the missing Authority to `ERRManual` on EVERY unaffordable Annex try, uncapped, freed only when a launch makes
  an order, which a village no army reaches never gets. Patch: `militaryGauge.Annexation.missingResourceReserveRatio`
  0.2 -> 0 (our `ares` / `goalhold` hold the Annex Authority). Check: no `pa MissingResources([])` at au >= cost with 50
  Influence, `pannex` follows; other factions' `ares` and Annex timing unchanged. Risk: Liberate / Pillage / abilities
  no longer wait on that reserve.
  Built (72) (9b469fd, unrun): Atreides' ~100 Spice steps every 900 s (g1410-1440, 2310-2340, 3210-3240; the g1500 tax
  240 vs 273) are vanilla `AIQuests.checkQuests` auto-completing Contraband Supply subquests (`CSW_*`: condition
  `Me_HasTRes` Spice 100, effect `TRes_Lose` it, for 30-100 Manpower / Influence / Intel / Authority / Favor; spawned
  every `Quest_Contraband_CommonDuration` 20 + `GracePeriod` 10 d once attribute 13 is held); the tax never enters it.
  `rules/questhold.py` wraps that `Subquest.complete`: a subquest whose conditions cost Spice (price from its own
  `Me_HasTRes` Spice entry, so `RM_FindValuables` 300 too) returns Invalid while stock - price + net x time left x
  TR_HARVEST is under the tax; vanilla asks again next pass. Row `qhold`. Check: `qhold` near g1410 / 2310 / 3210, no
  Spice step while short of the tax. Unread (no behavior hangs on it): why only Atreides held attribute 13.
  Built (57) (18e4506, unrun): Yanit (the leader's last +800, in `vheg` u1-u3 from g2340) had no army within RAID_R 400
  (members 511-830 away), so no raid row named it; a forecast capture is now reached like the leader's own village
  (`_press_reach(fc=True)`: BK_PRESS_R, BK_ATT_PRESS_R in attrition; `_launch_ready` still keeps the campaign's armies).
  Check: `raid` rows with `ax` > 400 naming a `vhu` village, then a member's Pillage on it.
  Built (61) (2125d85 + lead fix, unrun; narrows f50fa4e / ab70233's forecast-capture exemption): a leader forecast capture
  we can Annex now is Annexed (ours, out of the Peaceful Annex, which takes only a neutral) unless its PUBLIC landing
  (`vhc*p`) is within CAP_ANNEX_RACE_D 3 d (a guess: Annex 1.5 d + the walk); then the Pillage (0.5 d) is the denial left.
  `capcontest._forecast_lands_soon`, in siege 1e (`space why annex`) and raid's `ao_ok` / `aa_ok` skips (`fcsoon`). Check:
  a `vhu` neutral landing > 3 d out gets an Annex order, not a Pillage.
  Built (58) (47863e5, unrun; narrows d752092's own-picture-only Authority term): `vheg fin` 5-8 d vs 21-27 real was the
  public guess slots with no Authority wait (Atreides 12.5 / day vs an Annex ~205); a guess slot now waits cumulative
  cost / net Authority income - days since `vhact` (running occupations are paid, not in the cost). The g2160 blip was a
  landing emptying a slot until the next 30 s scan: `_drop_landed` runs before the throttle and forces the rescan. Check:
  the leader's `fin` within ~5 d of real at 26-29k, no 25 -> 5 drop; no `bkill level` 2 -> 1 within 20 g of a landing.
  Risk: a stock-rich Fremen-type reads late (its occupation still shows ~1.5 d ahead).
  Built (59) (ba45de3, unrun): the Ulval launch read H 261k vs 806k at contact: `_owner_armies` (`acc`) cut a busy owner
  army at any distance to BUSY_W 0.25 after Built 53's reach floor; busy armies within OWNER_REACH_R now count in full
  (inferred: fights 72-340 from Ulval g2853-2893, no per-army sighting rows). `fightb` / `fpw`: one pair per order per
  FIGHT_ROW_GAP 2 s (`inject._balance_before`, map `fbgate`; LOG-CONTRACT "Fight balance rows"). Check: a launch beside a
  busy owner stack with H near `sact` `ft`; row counts per match; `fpw` still pairs.
  Built (60) (33672b4, unrun): wave 1 split at first contact: at g1395 the 4 marchers within FLEE_R of the fight fell
  through `_march_join` to a Move to the ring while the 8 behind were called in, and in-fight armies were sent back to
  the ring once the 15 s join expired. `_rt_march` stamps any fight a marcher is in (`mex` / `mey` / `met`) and
  `_march_join` sends in-fight marchers there. Check: `bkcamp` `dact` Moves of in-fight marchers go to the `mbal` point,
  none to the ring while the stamp is fresh; fewer `loss flee`.
  Built (62) (5f939dc, unrun): the 5 healthy armies on the ring point (hp 91-100, g1421) were never called into the fight:
  go.py `gz_apc` admitted an army on the point before `_march_join` ran. The call-in now reads first (`gz_pa`). No ring
  detour: the defenders were Arrakeen's patrol ~110 around the base (13 `Patrol` Moves g1370), a ring 130 out is in its
  reach on any bearing, and a detour costs supply (100 -> 41 over 76 s), so the column goes in as one stack. `mbal` st
  was 174 / 68 / 74 until g1406 (above RETREAT 0.65); the refusal at st 59-64 after was a fair losing read. Check:
  ring-point armies Move to the `mbal` point while it is fresh; `kstrike` K near A.
  Built (64) (bf9e4e8, unrun; reverses 861eb99 / 9ee6e6c "still losing as a stack: nobody is called in"): vanilla's
  retreat latch is one decision per warzone but moves only the idle armies: at g1402 1 of 9 fled (8 under our Moves
  stayed), then 4, 2, 1 (9 `loss flee` in 35 s), each leaver cutting the stack by ((n-1)/n)^3.8 while st hovered 0.59-0.74
  around RETREAT 0.65. `_rt_march` holds a fight with a go marcher in it at RETREAT + 0.01 and calls the whole stack in
  whatever it reads, as `_wave_hold` does for the committed wave; exits stay the armies' life / supply floors, rotation and
  the go's end; a deliberate 0 is never overridden; `mbal` logs the real `st%`. Check: `mbal` st% < 65 with no `vret` for
  nm > 0, few `loss flee`, Fremen armies 12-13 through the first fight. Risk: no floor; add one if the stack dies in place.
- Govopen `073058` (6d03234): Harkonnen Governor win g1501 (invest g270, ballot 680 at C1, seat, 900 s hold). Works: the
  Governor chain, invest before the council, Built 43 (77 `chtx src mod`, no `src ai`), the deniers' defence (no legal
  winning move: stocks ~44 each vs 1219). Not exercised: Built 48 (`surp`: objective pursue / hold), cg4, Built 42.
  Built (56) (77c4462, unrun): Atreides at Authority 490-500 with 9 idle armies g240-1500 was out of supply reach of
  every candidate (`trippick` cst 195-261 > cap 96-108, `areach` n 8-16), and its Peaceful Annex was refused `vil` (< 4
  villages) g195-1097, then `inf` (reserve + 100) g1190-1520. `_pannex_ok(noreach=True)` (the `areach` call only) skips the
  village count and takes reserve + PANNEX_COST 50. Killplan `afocus` churn: each `drop gone` sat on an `areach` game time
  (the drop runs only after a failed launch); the `areach` block now runs after `afocus`. Arn-Al'nit's Liberate
  `NotEnoughArmies` with 12-14 armies is the OWNED_REQ gate (534k vs 309k = 1.73 < 2), kept. Check: no `afocus drop
  gone` on an `areach` game time; `areach` `pa` not `vil`; au leaves 500 with `pannex` rows. Built (63) (c2ea63f,
  unrun): Yanit g2330-2490 (Authority 192-252, no army reach, no launch) waited for a failed launch to get its Peaceful
  Annex (g2770). The `areach` reach test now also runs without a failed launch for an ability holder's capture focus
  (`_capture_focus`): an unreached focus gets the Peaceful Annex and stays a candidate; the drop stays behind `aend`.
  Check: a `pannex` row on the focus village with no `nolaunch` / `areach` before it; none for a reached village.
  Built (65) (339f553, unrun): `_stake_buy`'s stake line gave any non-Corrino faction in stake mode the 10% first-line
  target, so Atreides / Fremen (no CH_STAKE entry) bought stake lots (18 build / 4 price / 1 pool `chbuy m stake tgt 10`);
  a target of 0 now skips the line. Check: `chbuy m stake` only for Corrino / Harkonnen / Smugglers. Built (55) (3ee7f66, unrun): CN_PURSUE_MARGIN 200 -> 10 (overturns
  abd80f4's guess; C1 asked 680 for a reach of 475, paid 580; the clock is paused in a council, so `getFactionVotesLeft` is
  exact). Post-seat `block` clicks do put LossOfRights on the agenda (C2 had it), but 517 vs the holder's 896 could not
  win: `councilgate.emit_seat_unbeatable` (from `emit_outbid`) clicks only while the others' usable votes less the click
  beat the holder's + 10. Check govopen: C1 `fl size` n ~490, seat still won; no post-seat `block` while the deniers'
  pooled votes are below the holder's.

- Killplan `000633` (8bfc0c0): Atreides Hegemony win g3698 (231522: g4406), Arrakeen 100 -> 50%. Atreides kept all
  five captures after g940 (Sha-dud, Marnit, Damwahad, Arn-Al'nit, Zay-dak): 0 member orders on Atreides assets,
  `raid skip why race` on each before it fell (race skip runs before the cf4f37e contest), raid `ready` refusals with
  all power 0, no press (`bkpress wr` 0). Base damaged ~480 of 2830 s after 20k: windows 1-2 aborted at 0.88 / 0.79 of
  `need` (arrivals ~60 s apart), Smugglers struck alone g2695 (18 points), then 660 s nothing (`skip busy`: Harkonnen's
  Qadram siege, Smugglers' 4 neutral Pillages), joint strike g3535 (25 points at 0.14 / s). Peel accepts g1371 /
  g2201 on a leader finish read ~105 d (won ~50 d later); Fremen `accelerate` flips g1730 / g2680 on 135 vs 138 d.
  Fremen Authority 72 -> 452 unspent (`footx why 3` nc 0, need RACE_REF), Harkonnen 5 of 8 Annexes Cancel and 500 cap.
  Did not trigger: leader flip 277d06e, Pillage ban 07074f1, press readiness aedb302, contest cf4f37e. Arrival by
  life fired (`gfar` 0 after g1915 but Harkonnen g3365). Leader captures (1bb57f0, unrun): the race skip ran before
  the contest ranking; now a forecast capture (`vhu1`-`vhu3`, `vhs` 1/3, `capcontest.py`) is never a race skip, other
  neutral Pillages skip `rcamp` while the campaign is in phase 1-3, `_camp_holds` keeps admitted armies off neutral
  villages; `refuse` gains `ns` / `nh`. The press was not broken: the muster (`ph` 1, Pm 450k vs D 1.2M ~2800 g) held
  50-77% of in-reach armies (`ah`), `refuse ready` zeros are unmeasured. Check: `raid skip why rcamp`, a member
  launch on a `vheg` c1-c3 village, `ns` / `nh`. Reach reading (68ebdf8, unrun): Fremen's `footx why 3` means staging
  already within BC_FOOT_NEAR of the base (no foothold to buy), so RACE_REF 275 dropped every Annex over 96 while au
  went 72 -> 452; muster stamps `bks.FOOT_REACH` (`bcrch`) on why 3/1 (cleared by why 4/5, a capture, a rebind) and
  `annex/scoring.py` runs no race drop while it stands; the "pay and still hold the need" exception covers `rd` 1 too
  (Harkonnen at the 500 cap, need 215; overturns 2d945da's rd-0-only). Harkonnen's cancels were not ours: removeUnit
  (armies taken by a higher order) and fight retreat in Action; Zay-dak `tcan w 7`. Check: no `bkden` for a why-3
  member, Annexes at au >= cost. Hegemony finish (e410e70, unrun): the overdue clock (155b9e6) receded unpicked guess
  slots 1 d/d (Atreides c1 21 -> 29, c2 52 -> 62 over g2030-2280, `lv` = `lq` = 0) and slots stopped at three, so the
  finish was taxes only (40/d) and one +1800 read as 45 d; now the clock holds only executing captures, captures go on
  at one village per VH_ORDER_GAP 10.7 d past the last slot (not `fin0`), guesses are spaced a gap apart; `accelerate`
  enters at LVL_ENTER 0.8 x the leader's finish (holds at 1.0); peel refused for a sender at 18k+. Check: `vheg`
  Atreides `fin` ~50-65 at g2100, a +1800 moves it ~15 d; no Fremen `accelerate` within 20%; no `peace why peel` at
  18k+. Tail (d2f5d6b, unrun) replaces the flat 10.7 d: the slower of VH_ORDER_GAP and Authority income x `vv` / the
  dearest slot's engine Annex cost (`vhcs`), capped at the free villages left (`vhfr`); Fremen Liberate, cost growth
  and quests not modelled; victory.py 1297 of 1300 lines (split before adding). Check: Fremen / Smugglers / Harkonnen
  `vheg fin` / `fr` against their real capture pace. Base windows (8136edc, unrun): `skip busy` was Resupply (`bo` 4), not sieges: Harkonnen at 25-60% supply
  540-700 out (supply-bound, needs the foothold), Fremen / Smugglers healing after ring fights; the c75ce4e sync held
  (Fremen / Smugglers on the ring within 10 s of `due`), the plateau was 63 s with arrivals due, re-form after `kabort`
  is army readiness (M 286k g3215 -> 1.11M g3365), phases summed: muster 375-494 s, go 1470-1759 s (no long muster).
  Now the dispatch also takes Discovery orders and Resupply of armies at life >= BC_TAKE_LIFE 0.9 (`take` `bo`).
  Annex launch starvation (killplan 020953; regroup lend built, unrun): Fremen's Annex picks found `cand` 0 in regroup
  (phase 3: 18 of its 37 `claimx` siege refusals at held 65; Smugglers 28 of 48, Harkonnen 6) because the spare quota
  2.25 x Da sat above `Pm`, so nothing was ever spare; phase 3 now spares every free army (`phase.py` `sp_n3`: no go can
  depart in regroup) for `_launch_ready` and the Annex pick; phase 1 keeps the quota (its go waits on arrivals, so a lent
  army delays it), phase 2 never. Not claims: Fremen's Ulval try g2482 was the go's own departure (`due` 2483); most other
  Fremen / Harkonnen Annex `nolaunch` had `lo` + `su` + `rs` 10-14 of 13-18 armies (life / supply under 0.9, Resupply),
  Harkonnen's with no `claimx`; Smugglers' Dismantle ones mostly `fr` > 0 without `claimx`; `raid skip rcamp` is neutral
  Pillages only (by design). Check: `bcamp spare` in phase 3 with `nf` > 0, no `claimx` 65 in phase 3, an Annex / press
  order from a regrouping stack, `take` `bo` 1 when the go departs, no `nogo` slip after. Earlier: Harkonnen's Hal-Al'fir (g2368) / Qadlulah
  (g3274) Annexes were cancelled by `retreat act neutral` (`_rt_neutral`, 77faff8: en 214k vs my 130k, 30k vs 9.9k)
  that the pick's 1.25 militia estimate did not see; the row now carries the neutral breakdown (d3e2078, unrun: `nn`,
  strongest `nid` / `nbx` / `nby` / `nbp`, our centroid `nsx` / `nsy`, `nsd`, `nfo` its fighting target is ours).
  Check: `nfo` 0 and `nsd` > FLEE_R means a third party was counted (restrict `en`); `nfo` 1 with `nn` 1-2 means the
  launch's estimate was low (neutral-power check at the Annex launch). Held stack
  (8a50abd, ee0ae8a, unrun): Fremen's "bleeding marchers" were not marching: `strike` pass 3 and `focus` took armies
  claimed within 20 s (`bcmc`) as the campaign group, so the held stack field-fought and sieged Arrakeen from g2546
  before `gdep` 2599, one army at a time; both now take admitted march members only. Re-arm also needs the posted ready
  power `bcgp` at the near bar (the spent wave's M read 558k vs ring 16k), else muster without regroup. An army held
  more than BC_HELD_FREE_T 30 s before `gdep` gets no claim (free for Annex picks); the go takes a leader-village siege
  still walking in (not in Action; overturns c6c27ad / 91ac76e "never taken": the press already yields at the go).
  Open (live): muster (phase 1) staging claims (65) still refuse siege picks (`claimx` g3174, g3354; 17 Fremen / 15 Smugglers in 020953); freeing them
  pays only when a muster sits under its bar longer than walk + Annex (6 d): read muster durations. Check: no campaign
  ArmyFight / ArmySiege before `bcmem admit`, `bcamp take` `bo` 1 on a walking leader-village siege, `phase 2->1`
  after a spent strike, Fremen / Smugglers `cand` > 0 in a go's held window.
- Killplan `005819` (2af17cb): Atreides Hegemony win g3839 (000633: g3698), Arrakeen 100 -> 73% (go 1 -19 pp, goes
  2-6 ~8 pp). Held: no campaign ArmyFight / ArmySiege before `bcmem admit`; `take` `bo` 4 x22 / 5 x2; `phase 2->1` after
  `kspent` (g1595); `vheg` fin accurate (99 d at g860 -> g3830); retreat neutral `nsd` <= 71 (no third party). Found: the
  go departs with armies that cannot leave (`nogo low` = n, `approach wait` 50-130 s, trickle, every admitted army of
  goes 2-6 lost before the ring); go 4's ring at its floor (245k vs 239k) fled piecemeal before a commit; the held-free
  window freed Harkonnen's Sand-fir Annex (g3623) that the go took 22 s later; Atreides' forced peace on Smugglers
  (g3130, over the Aldalus siege) held its 9 staged armies 300 s; Atreides' five late villages (no Annex order after
  g521: Peaceful Annexations, inferred) were never in the forecast slots, so 528 `raid skip rcamp` rows covered them
  all. Agents on: the go's dispatch / ring commit / held-free window, the staged armies under a forced peace, Peaceful
  Annexation in the forecast and the contest. Open: the floor `need` is 14-19% of D (go 6: 330k vs en 0.9-1.1M).
  Forced peace (9874e76, unrun): `_emit_npstage` releases a member's staged armies while the peace's PeaceGracePeriod
  left (`getRemainingPeaceOfferingGracePeriod` x DAY, ~300 s after a forced peace) exceeds BC_NP_BACK 90 s (claims
  lapse, `bcmem release why peace`, `bcmc` dropped; row `bcamp nrel`) and recalls them to staging inside it (hold +
  Move, `nowar`). Overturns fd5a8e9's hold: 134810's trickle was the missing return. Check: `nrel` -> neutral Annex /
  capture orders -> `nowar` -> `dwar` with the armies at staging. Smugglers' Aldalus Annex (oid 48567) sieged 297 s
  with 2 armies at 11-12 hp after Atreides took the village (g2833, `sfire pr 0`; no enemy-village Annex completed in
  the log). Cause (985f49c, unrun): the owner change leaves the order running (`SiegeComponent.onChangeOwner` only
  disbands the militia); the Annex cost is paid when the capture starts and an owned village costs x1.2 (+ the
  enemy-village term): ~295 vs Smugglers' 243-283, so `checkActionOrder`'s start was refused silently (`pr` 0 = no
  action) for 297 s, and `ares` held 315 Authority for it, blocking Damwahad / Aranin. No rule covered it (`drain`
  needs defenders, `release` / `rejoin` progress). `annex/stall.py` `aimod_astall` (wired in behave.py) cancels a
  Military Annex in Action with no `occupationAction` after ASTALL_T 45 s of `price` (owned village, stock < cost) or
  `idle` (occupied, no militia, no action); a running capture is never touched. Check: `astall` -> `dstop` src
  `astall` -> `end` Cancel; no `sfire` `od` / `pr` 0 over 60 s without an `astall` row; none on `pr` > 0. Open: the
  refusal reason is inferred (row logs `au` / `cost`); the 134810 Aldalus stall (g3485-3730) may be the same.
  Peaceful Annexation in the forecast (e0ae095, unrun): it is a capture on the neutral village (`Structure.capture`
  `.captures` kind `PeacefullyAnnex`, `startTime` / `duration` 5 d x `Capture_Duration_MRatio`, cost paid at start,
  readable by every AI); a Pillage (Devastated: refund 1) or any owner change aborts it, war does not; the log's five
  were vanilla `checkPeacefulAnnexation` (0 `pannex` rows). `_live_annex` reads a running one (paid: no Authority
  wait); `_peace_ok` gives Atreides a likely-next route (Authority wait + PA_DAYS 5, no walk). `vheg` gains `u1`-`u3` /
  `pu1`-`pu3` slot village ids and `pk` / `pq` Peaceful masks; the contest (`rcamp` bypass, CAP_RAID_W, DEN_CAP_W)
  follows the slots unchanged, `_camp_holds` keeps the base push's armies. Check: `u1` = the village that lands, `rcamp`
  skips stop there, `raid start` Pillages of `u` villages, a CaptureAborted alert.
  Go dispatch (240fea0, unrun): `nogo low` = n is placement (a stack waiting for `gdep`), not a failed dispatch: every
  go had `admit dispatch` rows. A non-member army that would reach the ring more than BC_KS_DECIDE_T after `kdue` with
  no strike committed is not sent (`skip` why `late`; eight stragglers had `left` -4 to -61). `nogo` gains `lsup` /
  `dep`, `take` gains `ph`. Refuted: go 4's flight was right (3-4 armies, 245k, inside the guns vs `en` 420-700k;
  `melt` cannot fire between the floor and the Da bar), and the held-free window did not free the Sand-fir Annex
  (Harkonnen late, `wait` -57, armies in priority-5 Defense orders outside `garr`; vanilla's pick launched it). The
  real losses: go 1 Fremen `strike start why camp` took all 11 marchers at g1304 for a Trooper 88 away, then fled `en`
  380k; go 3 Smugglers walked through Atreides land on 135 max supply, fought Militia and starved with 222 s to walk
  (agent on both). Open: the `arrive` commit's up-to-60 s wait (0baa899) vs the standing wave: read `dep` / `arr` at
  contact before changing it.
  March losses (bf9bc58, unrun): go 1's `strike start why camp` (H 393k = the 387k group on the route, not one
  defender) was cancelled by the campaign's own march loop: `_ready_gate` read the fresh strike as `hold` and released
  all 11 marchers (`bcmem loss hold`), the strike (members only) ended `owner` 1 s later. go.py `gz_mk` now skips a
  marcher in `strc` (keeps membership; the whole-column strike stays, the 2026-10-25 rule). Go 3's starvation:
  `_arrive_gate` credited our land with the straight `ndland` distance while the zone route ran 1.3x (228 walked for
  177 gained), so 135 max supply passed at 78% projected life; the credit is now scaled by route / straight (`route`
  callers: count, march and sweep share the test), a stack that cannot finish goes to `gofoot`. 23 `starved` losses
  (Fremen 11, Smugglers 12). New: `approach` `su`, `strike` `Mc`. Check: no `loss hold` after `strike start why
  camp`; `pmx gfar` / `gofoot` for 135-supply stacks, no `starved` within 60 s of an `admit`. 7c39bd2 (unrun): raze.py's
  wave loop skips `strc` armies too (no other `march_release` caller reads the strike as a hold); muster.py's village
  refill gate scales its `ndland` credit by `shared._detour`, the one helper `_arrive_gate` uses. The Fremen column that fled strung out at raw 79
  vs 387k is covered by the march stack (9ee6e6c, below).
- Killplan `020953` (ef2c1cd: council commit hold on placed ballots, Governor race, annex hold / reach / apay, worm
  remnant cut, micro flee skip, raids vs Annex, astall, march / go fixes): council 1 passed (no freeze), Atreides
  Hegemony win g3752 (005819: g3839). Seen working: one `cnact commit` per faction at all 6 councils (`cap` 0),
  `areach` (67), `nlarm` fields, `apay paid` (33), `raid skip why annex` (585), `fskip` (168), `late` (378), `strike
  Mc`, `starved` 9 (005819: 23). Not exercised: Governor race, `ayield`, `agap`, `astall`, the `apay` refund, `raid
  abort why annex`, `nrel` / `nowar`, Cease Fire (Atreides never cast it). Base: the only siege was Fremen alone at
  g1160 (40000 -> 31944, allies ~100 s late); goes 1635-3330 dissolved (late `dep`, worm flees, `kabort`); no Atreides
  village taken (regroup lend for the Annex starvation: see Annex launch starvation).
  Go cohesion (analysis, no change): departure sync held (each stack admitted in one batch, `approach left` within
  5-15 s of `walk`; Fremen leaves later from ~250 out, as c75ce4e intends). The partners never arrived because the
  Harkonnen / Smugglers stacks were cut 300-550 out, 35-140 s after the admit, by worms and by Atreides field armies of
  340-650k fighting each stack alone (Smugglers at 805-845,920-1080 in 5 goes; Harkonnen 855-940,770-850 in 2): `onring`
  never showed them with more than 1-2 armies, and the 2060-2690 goes ended `kabort` at kdue + 61-66 with ring 0.
  Harkonnen's 39 s late start in go 2060 was a foothold Annex with no posted walk (by design).
  March stack (9ee6e6c, unrun): in go 2380 Smugglers' front 5 of 10 marchers (raw 0.74 x 0.8 enemy land = 0.59 vs
  Atreides' 346k at 861,1177) fled army by army while the whole stack was ~2.1 x; the rear half walked on to a hop
  100-135 away into the same fight alone (also go 1050 / 2060, Fremen go 2380). The warzone balance counts only armies
  within FLEE_R. Now `heal/retreat.py` `_rt_march` counts our and the plan partners' marchers within MARCH_JOIN_R (250)
  of a fight that has one of our marchers (raise only, not over a deliberate 0; row `mbal`), and a stack that holds is
  announced (`mfx` / `mfy` / `mft`): go.py sends its marchers in reach straight to it for MARCH_JOIN_T (15 s). Check:
  `mbal` raw% / adj% / st% / n; no `bcmem loss flee` while st% > 65; rear `dact` Move to the `mbal` point within ~20 s;
  `onring` for Harkonnen / Smugglers above 1-2. Column (5358975, unrun): raze.py's wave loop joins through
  the same `shared._march_join`; the strung column (go 2380: a lone Harkonnen army 156 ahead met 51k at raw 6) came
  from the send slot: each army walks to its own next zone hop (150-230), and an army whose Move ended stood idle to
  the next 20 s `bcap` / `bcdm` slot (six with 152 hops idled 12 s a slot, the one with a 231 hop never did). Now
  `_march_slot` re-sends a marcher whose Move ended at once; one still walking keeps BC_MOVE_T. Check: no `dact` Move gap
  above ~6 s between a marcher's legs; lead-to-rear spread under 250. Open: why the first legs stopped ~80 short of the
  hop target (positions froze g2408-2420); read the Move end rows if stops remain.
  Micro, one owner across warzones (a86f638, 7b5054a, unrun): vanilla `unitMicroManagement` runs one micro pass per
  warzone the army is in (`cf.armies` = `warzone.getEntities`), each with its own target / Reposition point, so a
  multi-warzone army got 2-3 orders a tick (Fremen 2808 / 21263: ArmyFight 7476, ArmyFight 17582, ArmySiege 2122; 198
  same-(army, kind, target) repeats within 1 s, all flips with another target between, no `_resend_pre` bypass). The
  attack stick now also holds a structure against another structure pick; `_repos_pre` skips a Reposition to another
  point while the accepted one (`rpt`, REPOS_OWN_T) is fresh. Check: `dact` rows without `src` with two ArmyFight
  targets or two Move points in one army-tick (46 / 12 in 020953) near 0; `astick` with a structure `tgt`.
  Worm-held marchers (309ead1, unrun): 4 of 7 waves lost 6-13 marchers to `bcmem loss worm` 330-410 from the base; the
  released army then met the go's `late` gate (59-70% of its later skips) or a vanilla Resupply and never rejoined. Now
  a member the gate refuses only for `wormonly` keeps its record and claim (go.py `gz_wm`, raze.py `dr_wm`), neither
  sent nor released, and marches on when the hold ends. The zone route already avoids zones with worm activity; the
  engine's `Move` takes a point only (fixed sand cost), so no finer avoidance. Check: after `wflee` on a marcher no
  `bcmem loss why worm`, `bcamp skip why worm` only while the hold lasts, then `approach` / position toward the base,
  no `skip late`. Route over the worm sand (d21ea26, no route fault): every hop of the 4 hit waves came from
  `aimod_route`; no worm row within 100-320 s before any hit, the first `wflee` had the worm 2-16 away (it surfaced
  under the column after the hop was chosen); the same sand ate Atreides' armies; Fremen (north) never hit. Built
  `rhop` (04bafb7, unrun: army / hop / leg-midpoint zone worm activity `aact` `hact` `mact`, `md`, one per army per
  20 s). Check: each `bcmem loss why worm`'s last `rhop`: `hact` > 0 = the fallback chose it; `hact` 0, `mact` > 0,
  `md` = the leg crossed an unchecked zone (check the midpoint zone in the route); all 0 = nothing to fix.
  Influence at the cap: nothing to fix. The cap is real (base 200, +200 CHOAM 30%, +50 per Landsraad agent / allied
  sietch with Al-Gaib). Fremen sat at 200 ~2040 s (~600 income lost), Smugglers at 550 from g3000 (~80). Every `cnasm`
  shows `rv 0`; Fremen's `lost` / `cut` ballots were unwinnable or already won; no one was Governor-eligible and no
  Influence spend denies Hegemony. Ruled out: a full bank ranked first in the trade give (`_pick_give` stock / keep;
  drains ~nothing, re-tunes 7e54758). Reopen only if a faction is refused on Solari while its Influence is capped. Reopened
  by the user's Landsraad agenda rule (charters are picked by invested Influence): Built (48).
- AI-POLICY.md compressed (3d58a5e): 230 -> 198 kB (history narration and per-match evidence cut to one-line "why not
  X" with commit ids; every rule, threshold, row name and docstring-cited heading kept; the kit preparer text fixed to
  `designate.kit_preparer`'s order). A second pass could cut 3b and 5a further.
- Choamcouncil `011037` (1062b2c): Fremen Hegemony win g2736 by passive gain after its last tax (29687 at g2280, +42
  per 60 s; nobody past 30k: A 29130, S 25668, H 25200). Held: `tpay` 12/12 ok; `vheg` running slots right (no far
  read, `ua` 0, `fr` 1 d at g2700); no neutral Pillage with `aa` true; `cut` 7 rows, no outcome flipped (late voters
  saved ~300 Influence). Found: paid Annexes given up (Harkonnen Gdak ~223 paid, micro `sxfail` retreat g1689;
  Atreides Tuo ~192 paid, `drain` cancel g1844; each then waited 420-470 s for Authority); priority-1 Liberates held
  the armies while an Annex was affordable (Fremen Ulval g1220-1570 ~200 s; Atreides Tuo g1940-2050 over the cost-18
  Zay-dak focus); Fremen's Sand-fir Pillage g2190 `aa` false while Ulval (87) was affordable (`annex_afford` saw only
  the waiting Kul); early voters paid 1070-1190 for lost ballots in council 1. Agents on: paid-Annex give-ups, raids
  vs an affordable Annex, Landsraad early voters, march losses. Left (annex/* is busy): the focus waits for a dearer
  top target while a cheaper one is affordable (Fremen Ulval 87 dropped `why late` for Kul 139 g2280; Atreides Tuo
  168 over Birnin 142 g1590-1698); Harkonnen's 12 idle armies g1391-1561 (`au` 262-312, `nolaunch` NotEnoughArmies /
  ArmyNotStrongEnough, `nlarm` all 0 from g1503); Smugglers' three unexplained -35 Authority drops.
  Raids vs an affordable Annex (b9126b3, unrun): the Annex idle query (f41297) never offers an army whose order is in
  Action at a besieged structure, whatever its priority (raid orders are priority 1), so the Ulval Liberate held 11
  armies ~350 s; `annexwait` only blocked new raids. Now `raid abort` / `split` / `keep` why `annex` frees our Action
  raids (one army finishes, the rest go) while `anea` is fresh within RAID_ANNEX_MAX; skip why `annex` also covers
  enemy villages; `annex_afford` reads every scored neutral candidate against stock + RAID_ANNEX_SOON 45 s of
  production. The `vtgt` leader's villages are exempt (the denial play: Atreides' Tuo Liberate on Fremen stays). Check:
  `raid abort why annex` after the first `nolaunch` of a streak, then an Annex `order` within seconds; none on a
  `vtgt` village. Hook for the focus agent: `valuation.py` aswap `goalhold` (`an_lgb0`) should let an affordable
  second candidate through when the dearer focus is not paid soon (Ulval 87 vs Kul 47 short); Atreides' cost-0
  Zay-dak focus never got an Annex attempt (no `nolaunch`).
  Annex holds yield (bc1addd, unrun): Fremen's Ulval (c 87, s 374-392) was dropped by the ring hold (`ascore` `hold`
  9-10) for the ring village Kul (c 139, 47 short at ~0.25/s, ~180 s), and `goalhold` also keeps a far own focus. New
  `annex/hold.py`: the ring hold lifts, and an own focus (rev 0) lets the `aswap` walk run, when the dearer target is
  more than AHOLD_SOON 60 s of Authority away and a candidate scoring >= AHOLD_SCORE 0.5 of it is affordable now (row
  `ayield`; the ring hold dates to the baseline / 038c84a, no later tuning). Check: `ayield` then an Annex `order` on
  `to`; `ascore` `hold` 0 on those scans. Not the hold: Atreides g1570-1698 (`aswap` ran, Tuo became affordable) and
  Zay-dak (best on `ascore`, cost 18 -> 0, no Annex launch attempt g1850-2070; the Tuo Liberate held the armies from
  g1940): the launch path never logs an attempt it did not make (sent to the scoring.py agent).
  Annex Authority (123d24c, unrun): the premise was wrong, no hold rule. Engine: charged when the occupation starts
  (`implStartOccupationAction` -> `useResources`); `AIOrder.stop` only ends the armies' ArmySiege; with no army of ours in
  range the occupation reverts in ~30 s and `endOccupation` -> `stopOccupationAction(cancel)` refunds the whole
  `sunkCost` (a cancel costs time and health, never the Authority). Harkonnen's Gdak Annex (229, paid ~g1640) finished
  at the g1689 retreat (ours g1695, h +800); Atreides' Tuo-Al'mah Annex never started (`sfire` pr 0 / oc 0) and its au
  222 -> 28 at g1840-1860 was vanilla's peaceful annex of Marnit (see Worm flee remnant). New row `apay` (why paid / retreat / drain; pr, ref, au, n).
  Check: `apay paid` then au -= ref; a stop with pr < 100 then au += ref. Open: Gdak's launch (g1589 `pick` req 1.25)
  read only the militia (`sact` H 29.6k) while Ey-ron's 231k relief (`fta`) was next door.
  Annex launch reach (8320da1, unrun): Harkonnen's 12 idle armies g1391-1589 failed NotEnoughArmies because the picks
  (Qadram / Hal-Al'fir / Alifiel 557-667 away, Ashesek) were out of supply reach: join.py `trippick` dropped every army
  (real `pick` cand 0) while the unfiltered `pick` simulation read cand 11; Patrol (priority below Annex 3) was not a
  blocker. After a launch ends NotEnoughArmies / ArmyNotStrongEnough, scoring.py drops the Annex / Pillage candidates
  no army reaches (`vsup`, path cached per target; row `areach`); `nlarm` gains ar / lo / su / fr / id; row `agap` logs
  a scoring pass >= 90 s after the last. Smugglers' -35 Authority drops were Underworld HQ installs (5 + 5 per HQ):
  UHQ_NEAR_AU 60 -> 180 so an install waits while an Annex is 124-181 short. Check: `areach` then an Annex `order` on a
  reachable target; Smugglers' au across `uhqx`. Open (needs `agap` live rows first): the engine's Annexation gauge
  gains Authority production / the average cost of the top 3 candidates, so a cheap candidate (Atreides' Zay-dak, cost
  18) waits like a dear one; a lift in annex/focus.py only if `agap` shows that dead time.
  Launch sizing (eecfec3, doc only): both premises refuted. Gdak's `join` sized on H 362k including Ey-ron's relief
  (`fta` 231k); only vanilla's pick saw the militia (REVERSING ~85); the join took all 8 spare armies, launched at M 331k
  and won at `b` 149. Atreides' 2-army Tuo Annex was the 12-army order 26662 (g1697) cut to 2 by `worm.build_worm_flee`
  `dstop` at g1733 (one pass, 12 -> 3), not a sizing miss.
  Worm flee remnant (32eb380, unrun): the 9 trailing armies of that order were on sand with the worm 1-13 away and
  fled together to rock (all `wsafe` in 2-9 s, none eaten), but `worm.py` only removes an army from an Action order and
  nothing re-adds it (`wresume` covers Regroup / Resupply), while the 3 at the village fought militia 110 s at `b` 0.03
  -> 0.0001 (2 died, the last `drain`-cancelled g1844 at pr 0). New `worm._remnant_cut`: after a removal in Action, an
  order balance (`getOrderPowerBalance`) below WORM_CUT_B (= RETREAT) cancels the order (row `wcut`); the next launch
  sizes the capture again. Atreides' au 222 -> 28 g1840-1860 (Influence -50) was vanilla's peaceful annex of Marnit
  (200 + 50; ours g1997, h +1.8k), not logged (`checkPeacefulAnnexation` has no row). Hegemony was flat only g1600-1997
  (29.1k at the end, 870 short); the dead time g1844-2000 is the Zay-dak no-attempt (above). Check: `wcut` then `end`
  Cancel in the same second after a `wesc` burst on an Action siege; no n 2-3 `fightb` at b < 0.1 for minutes.
  Peaceful annex start row (a5ab61b, unrun): vanilla's `checkPeacefulAnnexation` start now logs `pstart` (f, tgt, au,
  inf, cost, ic, days) from a wrapper on its single `useAbilityOn` call (`pannex.py` `_build_start_row`; aireport
  reads it). Marnit was weighed and judged right (sure, no army, 150 s, +1.8k, while the displaced Tuo Annex never
  paid); the cost is paid at the start, so no pending spend for the Annex rules to count; no cross-gate. Check: `pstart`
  with au falling by `cost` in the same second, the village ours ~150 s later; an Authority drop with no `pstart` = a
  start path missed. Open: a forecast of an imminent vanilla start only if `pstart` keeps taking an Annex's Authority.
  Hopeless-siege audit (07bf1b9, unrun): 26662 was the only Action siege in the killplan / choamcouncil / govlead /
  pivot4 logs of 12-17..18 that bled > 100 s; every other losing siege was ended by the fight retreat or `drain` within
  20-100 s. ~14 low-b sieges (< 0.1, n 1-3, 0 deaths) won (Tab-lab 14502 in 333 s at b 0.001-0.05 with 1 army) and 29 of
  41 `drain` holds ended Success, so no general "b < RETREAT and pr 0" cut (b and the forecast do not separate won from
  lost; a death trigger would have cut Sand-fir 43397, which won). `worm._remnant_cut` now skips a main base (a base
  strike has pr 0 on purpose; `bkbal` judges it) and a capture in progress (pr > 0). Check: `wcut` only where `sfire`
  pr is 0. Open: a wear-based cut (deaths + pr 0 for a settle time) needs a second case from a live match. Open: why Gdak's pick went `sel` 0 (g1532) -> 4 (g1589) at the
  same req / cand.
- Govlead `012646` (1062b2c, time cap g5481, no win): Harkonnen `cnest` `el` 1 g241, `vplan` gov / charter, `cnobj`
  `pursue` g271 with 8 invest rows, DuneGovernor won at C1 1523-219 (paid 1250 of 1250 vs ~150 real opposition), then
  C2 LossOfRights passed 343-335 (Atreides 180 Influence) with Harkonnen at 210: tenure ended ~300 s short of a
  Political win, `inel` g1203 to the end (the L-macro grant is not repeated, so late rules went unread). `block` later
  held the Governor off C9 against Fremen. Found: deniers could not block in time (`councilsteer` `emit_outbid` waits
  for the score to reach CN_CHARTER_MIN 50, Harkonnen hit 52 at g481 with reach 27 vs need 53; at g361 a block was
  winnable); C1 deny deadlock (`council.py` `cvs_fre`: no single denier covers the ~1500 margin, each casts free votes
  only, pooled they had 3744; pivot4 C8 6214920 must hold); the pursue ballot goes all-in; `emit_surplus_cut` counts
  Smugglers' idle 880-1160 bank as opposition, so C3 Atreides 960 / Fremen 1030 went on landslides. Sent the cut and
  all-in evidence to the Landsraad early-voter agent. Built (0152d5b, unrun): `checkAction("Votes")` placed and
  committed an uncommitted faction's ballot in one call, so early voters never saw later ballots; `build_council_commit`
  (wraps `LandsraadManager.commitAction`; empty phase = clean hold) holds an AI faction's Votes commit until council
  time left <= CN_COMMIT_S + CN_COMMIT_GAP per pending AI faction, one commit per turn; the placeVotes wrapper's first
  call per council (marker `cnvt`) is the full logic, later calls only trim; an uncommitted faction with a placed ballot
  counts CN_TENT_MARGIN, not its whole `getFactionVotesLeft` (the idle-bank case); `topup` (last committer only,
  CN_TOPUP_MAX, within stock - reserve) raises a ballot short of the reach (SisterhoodInvolvement 106/105); order is
  cut / topup, then lost (changes ea8081c). Check: `cnact` `commit` staggered, `cut` rows for early voters, `topup`
  `res` 1 vs the `cnr` winner, `cnpay` `pi` below H 1330 / A 1380 / S 1190 / F 1400, no `cnasm` repeats. Open: the
  Governor pursue all-in (TESTBED ~688), `deny` sizing against the leader's whole votesLeft, the live tick / phase end;
  deny timing / deadlock next.
  Killplan 5ef16ad (02:45) froze at council 1 (g600, 77 s): the commit hold waited on the Votes phase's council time
  left, and in single player that clock never ends the phase (`LandsraadState.isEnded` / `checkEndTime`: only a timed,
  multiplayer council), so the wait was ~284 council s at fast config. Fix 32a46aa (unrun): the hold releases once every
  AI faction that can commit has placed its ballot (`cnvt` = council number), then one commit per turn in list order;
  CN_COMMIT_S / CN_COMMIT_GAP removed. Check: killplan council 1 passes, one `cnact commit` row per faction (`cap` 0).
  Governor race (abd80f4, 7bb2667, 32a46aa, unrun): (1) `emit_outbid` blocks on the pursuer's projected score
  (`emit_pursuer_reach`: its increment + Influence / 10 clicks before the lock), no longer waiting for CN_CHARTER_MIN 50;
  (2) `cvs_fre`: when no single denier covers the margin, the public pool (factions at war with the leader, not yet
  voted, no recent defection) pays equal shares (`fl pool`); the free-only fallback of 6214920 stays for an uncoverable
  margin (pivot4 C8); (3) the pursue ballot (new `councilpool.py`) asks the reach of the factions at war with us (open
  votes + `getFactionVotesLeft`, CN_TENT_MARGIN once placed) + 9 + CN_PURSUE_MARGIN 200 (`fl size`), the rest kept for
  the tenure; all-in when the reach is above `want` (`fl reach`; TESTBED's all-in line updated); (4) a leader's placed
  ballot counts CN_TENT_MARGIN in deny `ld`; (5) LossOfRights revokes all charters (`Charters_LoseAllActive`), so
  govlead cannot re-grant after council 2: read the late rules from govhold. Check (govlead): `cnact block` before the
  score reaches 50, `fl pool` rows summing to ~ld + 1 - sd, Harkonnen `fl size` / `reach`, its `cnpay` and council 2.
  Govlead `023737` (ee21445, time cap g5453): commit hold, `cnvt`, `topup`, early `block` (g360, score 34) and deny
  followers seen working; `fl pool`, `fl size` / `reach` not exercised. Found (sent to three fix agents): (a) `council.py`
  `cv_trim` drops the objective's own sized ballot on every later call (C7 / C9 Governor `trim n 0` for Atr / Fre after
  their `vote` rows; the vote fell to income votes) and zeroes income-covered ballots (C1: Harkonnen's own CouncilSpeaker
  ballot trimmed to 0, the charter lost 26-1, `inel` g601-g4810: the race lost); (b) Influence for nothing: `_pending`
  counts a faction that placed 0 after its first call as its whole bank (C3 Har 1040 on 1044-6), `cut` skips faction
  votes, the fixed commit order leaves Harkonnen the blind first mover; (c) the charter race: the pursuer clicks once a
  pass to best + 1 and loses 56-58 to the blocker's last answer with 1220 idle Influence; blocks with nobody eligible
  (g601); the C1-banked 56 handed Fremen the Governor slot at g3998 with no deny until g4119; the C9 last-pass lead of 1
  lost to Fremen's next click; C8 one poor blocker alone. Built (b) (57e3c48, unrun): `_pending` counts a faction
  whose first call ran (`CN_VOTED`) or that placed a ballot at CN_TENT_MARGIN, so `lost` / `cut` / `topup` no longer
  see an idle bank (faction-choice ballots already went through `cut`; only `gv` / `cg` are skipped); the commit turn
  starts at council number mod faction count, so the blind first mover rotates (a ballot pays at the close, win or
  lose). Check: `cnact commit` order rotating, C3-like `cut` `ld` near the real opposition, `cnpay` pi. Built (a)
  (c30a3a0, unrun): later calls (`again`) re-derive the objective's resolution `tr` (`cv_ag`); `cv_trim` skips it and a
  charter we own (the C1 CouncilSpeaker renewal) and scales other ballots down by the excess Influence (`pif` over the
  cast votes beyond the vote income, steps of CN_VOTE_STEP, never below the free votes), overturning 1b1d2ad's whole-
  ballot drop (the choice is readable). Check (govlead): C1 Harkonnen's CouncilSpeaker `cnv` kept, `cnr` yes, no `inel`;
  C7 / C9 the deny `vote` still in `cnf` `pl` after `trim`; the stock after `cnpay` vs the `cnres` reserve. Built (c)
  (8117b30, unrun): the pursuer clicks to max(50, best other + 1) in a loop within one pass (stops at the target or a
  refusal; a tie goes to the earlier `firstInvestmentTime` per charter, so it is not relied on); `emit_pursuer_reach` is
  its whole stock at the last pass's yield and a block must lead by it (overturns abd80f4's one-click-a-pass reach), so a
  rich pursuer is met by the ballot deny, not clicks; a block needs the target publicly eligible (`cnfin`); a `watch`
  faction blocks once the banked Governor score is >= 50 and a rival is eligible (`cnact block` obj `watch`); the
  richest denier clicks (`rich`). Open (live): a pursuer front-load margin beyond best + 1. Check (govlead): several
  `invest` rows a pass, no `block` while all `inel`, `watch` blocks from the pass after a rival turns eligible.
  Killplan `030945` (4fadf5d: march stack / column, worm-held marchers, micro one owner, regroup lend, `rhop`): Atreides
  Destroyed g2922 (base kill), then `end: win Hegemony Fremen g4097`; HEALTH OK, closed normally. Seen working: rear
  `dact` to the `mbal` point, 0 `bcmem loss worm` after 90 `wflee`, micro two-target ticks 3 of 2332 (was 46), `bcamp
  spare` phase 3 with `nf` > 0 (33), `apay` refund, the three-way base commit (Smugglers `kstrike` melt + two directs
  within 5 s, 89% -> 0 in 190 g). Wrong / sent to fix agents: (1) Atreides never defended (Defense orders lived < 1 s,
  `retreat` raw 0 on the base warzone, 442 Flee vs 7 Attack, ~1M power idle 200-320 out at Rabnah, `stay why home` 0);
  (2) 35 `bcmem loss flee` on 73-100% hp marchers after `mbal` st > 65, every flee a src-less vanilla micro Move;
  (3) post-kill `vdec intervene` held g3020-3960 on `kd` 3 d while the real go took ~30 days (kittimeout, kabort g3795),
  `disrupt` only at el 1; (4) Smugglers' Qadwaz Liberate raid sat 110 g at supply 6-34, lost 3 of 11, took nothing;
  (5) Atreides' Landsraad infiltration fell 2 -> 1 at the g2101 agent re-offer, Cease Fire refunded g2266 and never
  castable on the base. Not exercised: `astick` structure, `wcut`, `ayield`, `astall`, `dr_jn`, raid abort annex.
  Built (1) (81283a0, unrun): `_rt_homehold` never ran because `mbd` was set only on the raw 1.0 (no enemy) path; a
  real base fight ends at `_rt_log`, so vanilla's retreat cancelled the priority-10 Defense orders (94 `stop src
  unitMicroManagement`) and `mblock` (185) kept fled armies out. `heal/homehold.py` `_rt_mbd` now sets it after
  `_rt_latch` on every path (a priority >= 10 Defense for a structure within FLEE_R of the fight, armies still walking
  in or one of ours there on it); retreat.py 1298 -> 1269 lines. Check (killplan): `stay why home`, Defense order
  lifetimes, few `stop src unitMicroManagement`, Atreides `micro` Attack over Flee near the base, `mblock` down. Open
  (live): whether the walkers arrive in time; the warzone balance still counts only FLEE_R.
  Built (3) (ecbfdff, unrun): `kd` 3 was the killplan lever (`KILL_DAYS_DIV` 200) and `run` mode dropped the
  pre-strike days at phase 1, so a 30-day muster + kit wait + walk never counted. Until a strike is committed with no
  damage, `victory.py` counts the campaign's own pre-strike days: muster = prior assembly left, a go on the walk =
  `GO_DUE` (`mode arr`), overdue counted again (155b9e6's rule), a regrouped go at least the days already taken; a plan
  whose arrival + kill no longer beats `elr` is rejected and a leader falls to `disrupt`. Check (killplan): `vplan`
  `mode` / `kd` vs the first strike row, `rej kill` and `disrupt` before `el` 1 after a stalled go. Open (live): before
  the go pass the muster is still the prior (no walk / kit read).
  Built (5) (21626df, f3604af, unrun): a level is the agent count on the category (`getRawLevelCap`) and the 600 s
  reroll re-picks by weighted random (`pickMapWeight`); the linear `AG_W - rank*1000` gave Landsraad ~1/4 of the
  picks. `agent-steer` now boosts only the first offered rank (lower ranks keep vanilla's weights until it fills;
  opening Field and base-kill Landsraad are `AG_OPEN` / `AG_BK` tiers above); `agent-kick` also covers Atreides and
  kicks only when a reroll can raise Landsraad (level < 2, min(slots, agents - Field-open picks) > agents on it).
  Check (killplan): Atreides `opag` fills Landsraad after Field 2, `ophold` `inf` keeps `ILandsraad l 2`, no `agkick`
  every 120 s, `MCeaseFire` held, `opcfb` / `opcast why base` on the besieged base.
  Built (2) (84d6623 + hook, unrun): every flee is vanilla's balance retreat (a `Resupply` order + `forceFlee` of the
  whole warzone in one call at <= 0.65; 31 of 35 losses follow an `order Resupply`), not micro; most were at `mbal` st
  32-58 (lost fights, correct). Amplifier: vanilla's latch shared `rlatch` with our forced zeros, was read before the
  raise-only passes (`zforce` skipped `mbal` / `bkbal`) and held 0 for 10 s (g1976.5 `wzb` raw 13826% adj 0).
  `heal/vlatch.py` `vanilla_latch`: own map `rvlatch`, read after the raises and before the home hold, released
  above `RETREAT_RELEASE` 1.0; row `vret` (nm / nj marchers in / near the fight). Check (killplan): no `wzb` adj 0 at
  raw >> 100 after `mbal` st > 65, fewer high-hp `bcmem loss flee`, lost fights still flee. Open (live): what dips
  a raised balance on the first tick (`vret` nm > 0 with adj% < 65).
  Built (4) (f3504d3, unrun): Qadwaz stalled at `pr` 0 (`sfire` `dn` 3 Fremen armies in the circle, then `ml`), supply
  ~124 at Action -> 6-34; all 8 raids of the log spent 0.76-1.02 supply per unit to Action against SUP_U 0.35, and the
  abort pass never judged Action at progress 0 (only `strat drop weak` ended it). Liberate refills like Pillage, but
  only when the 6 days end. `world.py` `aimod_raidsup` prices an owned village's walk at RAID_WALK_U 0.7 with no refill
  credit (neutral pillage unchanged); `raid.py` `starve` stops our own stalled Liberate while its armies can still walk
  home. Check (killplan): `raid refuse why ready` `ns` on far leader villages, `raid abort why starve` before armies
  fall under the way home. Open (live): a Qadwaz-sized Liberate still launches (the abort is the real stop); the
  constants come from 8 raids.
  Govlead `033747` (41c6a37: Landsraad trim keeps the objective, idle bank / commit rotation, charter-slot race): 14 min,
  HEALTH OK, closed normally. Nobody won Governor: all four Governor votes denied by 3-16 votes. Worked: no trim
  zeroed an objective ballot (C7 later-call `trim` kept `pl` 320 = `vote`), `cnact commit` rotates H A S F -> A S F H
  -> ..., `cut` `ld` near the real opposition after the blind first mover (C3 79-94, was 1040), several `invest` a pass
  (Fremen 10 at one tick), no `block` while all `inel`. Not exercised: `watch` block, `topup`, `request`, `abstain`.
  Wrong (sent to fix agents): (a) hopeless all-in pursue ballots: Harkonnen C1 1270 against 3700 in other banks (lost
  by 3), Fremen C7 1040 / C8 200 / C9 200 + ~210 in clicks, all lost; the pursuer kept nothing, so Harkonnen (2 then
  33 Influence) lost its CouncilSpeaker renewal at C2 and was `inel` g1203 to the end; (b) Influence on lost ballots:
  Smugglers C5 390 on two faction-choice charters (lost by 22 / 28; `lost` judged against the leader's placed ballot
  before the last mover's cut), Harkonnen C9 120 on a non-winning choice, Smugglers C4 700 on the Diplomatic
  Congresses for Fremen (650 Influence; it did end the Fremen-Smugglers war, `dstat` 46177, for ~140 s: whether that is
  worth 650 is open, `_cg_score` has no Influence price per war).
  Built (a) (f7e2124, unrun; overturns 32a46aa's all-in, chosen on 012646 before the deniers could pool): a pursue reach
  above `want` casts only the free votes (`fl wait`, bank kept); `_objective` holds the invest clicks (`cnobj
  pursue/wait`, contest reserve kept) while usable votes minus the clicks fall short of the at-war reach + 9 +
  CN_PURSUE_MARGIN + 1. Owned charters stay trim-exempt, so the kept bank pays the renewal. Check (govlead): `fl wait`
  with `want` = free votes, `fl size` thin wins, `cnpay` near 0 on lost Governor councils, Harkonnen's CouncilSpeaker
  renewal kept, no `inel` after C2. Open (live): whether the bank ever becomes winnable against the pooled deniers'
  worst-case reach (no explicit renewal reserve either).
  Built (b) (d810fe1, unrun): `councilsteer.emit_lost_drop` also drops a ballot when our choice plus the votes we can
  still raise is not above the best other choice plus what each uncommitted faction already backing it can still raise
  (`_answer`); before, a pending rival's placed ballot only added CN_TENT_MARGIN to our side (C5: Smugglers kept 230 /
  160 against Fremen's 280 / 270 with 1215 Influence unspent; C9 Harkonnen 120 likely the same). `topup` unchanged.
  Check (govlead): no `cnpay` on charter ballots with `cnv` `w : false`, `lost` by the poorer faction in later calls, no
  leading ballot of ours dropped.
  Killplan `040226` (d5799d2: the five 030945 fixes): `end: win Hegemony Atreides g3401` (Arrakeen not killed; 030945
  destroyed it at g2922); HEALTH OK, closed normally. Arrakeen 100 -> 75% in three waves (g1590, g2195, g2586-2690),
  each committed with a ring at 16-50% of Atreides' home D (1.06-1.49M, 11-14 armies) and annihilated (`wzb` 3000x
  after). Worked: vanilla latch (no `wzb` adj 0 at raw > 100, high-hp flee losses 35 -> 17, all after low `mbal` st);
  own-base hold partly (`stay why home` 8, Defense orders lived 2-76 s, no `stop src unitMicroManagement` on a
  priority-10 Defense; Flee still 196 vs Attack 163 near the base); raid gate exercised (15 `refuse ready` with `ns`),
  no raid / `starve` abort. Wrong (sent to fix agents): (1) piecemeal commit: `kstrike arrive` / `melt` at ring 210-552k
  vs D 1.1-1.3M with the other members ~500 away (`bkcamp/go.py`); (2) Harkonnen marchers on `take` of villages
  1310 / 1193 during the strike windows g2220-2260, g2480; (3) Fremen phase 2 -> 0 `stale age 45` at g3400, M 1.44M vs D
  1.06M, just before the third go (`bkcamp/phase.py`); (4) Smugglers' march starved en route (12 `bcmem loss starved`
  g1535-1585, `approach su` 44-58%); (5) the kit (DefenseSabotage) never rebought after g1700: `opbuy` `kr` 500 against
  Intel 211-492, waves 2 and 3 without it, `kitwait eta` 692-813, `kittimeout`; (6) `victory.py`: after the first damage
  `pfl` is false, so every re-muster (450-600 g each) counted kd 1; all three held `intervene` g1260-3400 with `es` 65-175
  vs `elr` 57, `rej kill` / `disrupt` only at el <= 1, no denial on Atreides' villages (`raid skip rcamp` 294); (7)
  Atreides Landsraad fell 2 -> 1 at the g2102 reroll again and 11 `agkick` (every 120 s) never raised it (Field 2/3, SG
  2/2, CHOAM 3/3, Landsraad 1/2; Cease Fire left the held list g2634-2694, no `opcfb`); (8) home defense: at
  g2586-2596 the base fought alone at raw 0-12 vs 730-865k while two priority-10 Defense orders were cancelled by
  `checkRegroupOrder` within 6 s. Open: `vret` nm > 0 with adj < 65 (g1649, g2196, g2638); Smugglers' Birnin raid
  refused for supply 16 of 16 from g2300 (RAID_WALK_U fit to 8 raids). (2) was a misread: the `take` rows are
  `_ready_gate` pulling armies out of a vanilla Resupply (`bo 4`) at Harkonnen's own villages back into the campaign
  (the row's `ph` is the order phase); no code releases a go member to a capture. Harkonnen missed the g2195 strike
  because all 12 armies were below the life floor (`nogo low 12`, due 2172, `dep -205`; `skip late` hp 6-90, 319-411
  away): a strike-gate / heal-timing matter, handed to (1).
  Built (3) (3822bf0, unrun): the g3400 `stale age 45` came from victory's level flip (`vdec` 3350-3360 `disrupt lvl 1`,
  back at 3400): every member's pass left at `PLAN_LEVEL < 2` before stamping `bcseen` (age is game s). A gap over
  `BC_STALE` now pauses instead of resetting to attrition: muster / regroup clocks (`since`, `bcpt`) move on by the gap,
  a go re-arms at `p_rearm`'s force test (go again with a new go time, else muster); row `phase from=to why paused age`.
  Check: no `why stale`; after a plan flip with a go up, `paused` then `2->2` with M over the bar.
  Built (5) (9153096, unrun): the kit (Defense Breaches quote 500 Intel + 500 Solari, MDefenseSabotage) was bought once
  (g1342) for both g1590 / g1700 casts; Fremen earned ~0.3 Intel/s (a rebuy ~1400 s, waves 400-600 s apart) while
  Harkonnen (no Landsraad 2) sat on 410-490 Intel unused g1040-3062. The reserve now posts the preparer's Intel gap (map
  `bckn`) and the goods pass asks partners above TR_KEEP_INTEL for it (`tneed` / `tdec` `own kit`, after Influence,
  before the goal needs). Check: `own kit` Intel offers to the preparer accepted, its Intel over 500 before each wave, a
  kit cast per wave, fewer `kittimeout`. The Solari half needs no reserve (checked on 040226 / 043714): every kit-wanted
  `opbuy` row had Intel under 500, Solari over it except g2889 040226 (I 481, S 289; recruits `buyx` spent it, a hold
  would starve the army). Lever if a live `kitwait` shows Intel ready and Solari short: CH_KEEP_SOL while `bckn` is set.
  Built (6) (ce3e699 + 3c4ed40, unrun): the run estimate kept the lever-shrunk prior (`kd` 1-2 vs `elr` 57) because the
  observed pace replaced it only when faster (f268f14). It now replaces it both ways from the first-damage anchor
  (`VK_T1` / `VK_LS`): days since the first damage include re-musters and walks and grow while a re-muster idles, so a
  wave that does not come in time rejects (`rej kill` -> `disrupt`). The anchor outlives `disrupt` on the same leader
  with its clock frozen (`VK_TP`), so a relaunch needs `elr` to grow ~56% (VP_SAFE / VP_KEEP) or the base to lose life to
  someone else; a healed base or a new leader drops it. Check: `kd` growing between waves, `disrupt` before `el` 1, `kd`
  constant under `disrupt`, no flip back, raids / Annex on the leader's villages after it.
  Built (1) (march pull, unrun): wave 1's lone Fremen ring followed 12 Smugglers marchers released `bcmem loss starved`
  50-170 from the ring at supply 58-72% (they left at 100%): `_arrive_gate(march=True)` charged the ring fight's drain
  like the entry test; the pull now fires only when the rest of the walk runs the army dry (narrows cd6f526). A
  coalition departure hold on summed ready power was built and dropped: rebuilt from the rows it would have held none of
  the three waves. Wave 3 (ring 450k + arriving 554k = 0.8 D, nm 2) was a joint wave too weak, no gate fault; a commit
  gate on ring + arriving under the mass bar repeats c4e8166 / 1ecb7bb (zero strikes) and was not built. Wave 2's cause
  is different: Harkonnen's 12 marchers left ready (`su 100`, Pm 534k) at g2100 and were all lost at g2150 (`bcmem loss
  claim`, then `skip late` `bo 4` hp 6-90, 320-410 from the base) to vanilla Resupply after a fight on the way; to fix
  after the heal batch (it touches heal/*). Check: `bcmem loss starved` near 0 within 200 of the ring.
  Built (8) (7236007, unrun): `checkRegroupOrder` cancels any phase-3 order 5 s after an army stops path progress, so
  the fighting defenders' stale clock killed main-base Defenses 1-5 s in (g2611 / g2615); `strike.py` pass 1b now sets
  the stall clock of fighting armies in every Regroup order (dc91311 did it for Military-on-structure only). Vanilla
  `checkStructures` made the base Defense only at `SiegeComponent.isUnderAttack`, so the ring fight g2586-2610 (11-14
  armies home, raw 0-12) had no order, no hold, and fled: `heal/homehold.py` `build_base_alarm` answers true for an
  active main base (vanilla then makes the priority-10 Defense at the first at-war unit within 80), and `_rt_mbd` holds
  any fight within `HOME_HOLD_R` (2 x FLEE_R) of our main base. Check: Defense `order` before the siege dacts, no `stop
  src checkRegroupOrder` on a fighting Defense, `stay why home` at each strike, `micro` Attack over Flee near the base.
  Open (live): `vret` nm > 0 with adj < 65. Defense pulls on a neutral raider: Built (17).
  Govlead `042317` (4a05a8f: Governor pursue f7e2124, lost-ballot answer d810fe1): ended on time, HEALTH OK. Influence
  paid on lost ballots ~10 (033747: ~1700 + 390 + 120 + 700). Worked: (a) Harkonnen `fl wait` at the C9 Governor
  (would have cast 1626 vs Fremen 1750 + Atreides 550; bank kept 1500), CouncilSpeaker renewed C2 / C5, no `inel` after
  g240; Fremen won the Governor at C9 1630 vs 26. Wrong (sent to fix agents): (1) d810fe1's `_answer` counts an
  uncommitted rival's whole spendable votes, so two winning ballots were dropped (Fremen Infrastructure 250 vs 158,
  Harkonnen CouncilEye 200 vs 174; the deny rivals only cut / committed); (2) `zero` (`fl room` / `fit`) at C9: Atreides
  zeroed a leading 1300 TaxNegociations ballot for a 550 Governor deny, Smugglers a leading 1510 then cast 0 (the
  Governor already decided), and the charter fell to Harkonnen 39 vs 30; `topup` want 60 vs final ballot 50; (3)
  Harkonnen's reserve `rsv` 1500 = its Influence cap from C5 to C9 (income wasted), a leading 1130 WaterSellerUnion
  ballot trimmed to 100 free votes and lost 148 vs 151; no invest click all game (`cnobj pursue/wait` rdy 0 with cs > sc).
  Not exercised: `request`, `abstain`.
  Built (g1) (fb66d0b, unrun; narrows d810fe1): the answer test of `emit_lost_drop` now applies only to a ballot behind
  the open ballot (`ours <= best`) with paid votes (`mine > getFreeVotes`); a leading or free ballot is kept. 033747's C5
  shape (behind, the leader raised) still drops. Check (govlead): no `cnact lost` on a leading ballot; each `lost`
  against the session's `cnr`.
  Built (g3) (8fb0519, unrun; narrows f7e2124's kept contest reserve to winnable contests): `rsv` (opp reach - vote
  income, clamped to stock) became Harkonnen's whole 1500 stock C5-C9 because Fremen's 1750 alone beat anything it could
  hold: income lost at the cap, a leading WaterSellerUnion ballot trimmed (148 vs 151), no click ever released. A
  `pursue` / `hold` reserve is now 0 when (Influence cap `getMaxResStock`, or the stock if higher) + vote income < reach
  + 9 + CN_PURSUE_MARGIN + 1 (`pursue/wait`, no click); below the cap a bank the cap would make enough is still saved.
  Check: `rsv` 0 against a richer opposition, Influence spent on ballots it can win, no trim of leading ballots, `cnact
  invest` when winnable. `deny` against a hopeless leader: Built (g5).
  Built (9) (747d636, unrun): wave 2's Harkonnen stack was not lost to a fight (`wzb` raw 100 throughout): neutral Rebels
  in Aswmah by its main base drew a priority-10 main-base Defense (g2147.5, `order Defense prio 10 n 14`) and the
  main-base pick (`P_MAINBASE` 100 over the campaign's 90; `home_late` passes with no base loss seen) took all 12 marchers
  700 out; they fought a MissileBattery / militia on, and when the Defense ended `Success` (g2161.5) the orderless stack
  got vanilla Resupply and `disengage`. `bkstate.base_raiders_only` in `heal/picks.py`'s main-base marcher branch now
  keeps marchers on the go when the base faces raiders only (no besieging / occupying faction, no renegade takeover, no
  at-war army within LOCAL or heading there: `bcmem keep why raiders`), the village `dkeep` rule; any faction presence
  keeps the old rule. Built (8)'s base alarm makes such Defenses more frequent, so this is needed with it. Check: a Rebels
  Defense at a main base lists home armies only, the stack marches on; a real siege still pulls marchers. Open: an
  orderless ex-marcher after a real Defense gets Resupply rather than rejoining the go.
  Built (g2) (7dbb60a, unrun; refines a80d885 / 6137e0c / 0152d5b): at C9 Atreides' pooled deny share (550; `pl` 3268 vs
  reach 1626, the others' caps carried it) went through `emit_shed`'s room pass, which zeroes leading ballots too (Tax
  1300, then lost 39 vs 30); Smugglers' fit shed held the objective's whole deny reserve for a decided deny (`want` 0)
  and zeroed a leading 1510. Only the part of a share the others cannot carry (`sfl2`) may now take a leading ballot
  (`emit_shed` `lead`), the rest is clamped to the room (`setVotes` refuses a short room); a `want` 0 deny keeps only the
  war / break chests. `topup res 0` at C8 was the undo test comparing total placed Influence with stock - reserve (~5
  margin): a raise paid by income votes now stays. Check: `zero fl room` only when the Governor `vote` `pl` < reach, no
  `zero fl fit` at `want` 0, `topup res 1` matching `cnv`. council.py is at 1295 / 1300 lines.
  Killplan `043714` (57a7e64: Built (1) march pull, (3) pause, (5) kit Intel pool, (6) observed kill pace): `end: win
  Hegemony Atreides g3001` (040226: g3401), boost seen (max 1600 -> 20900), HEALTH OK, closed normally; the report reads
  "Smugglers disrupt vs Atreides g2120-g3001: stalled at mobilization". One wave only (g1665: Smugglers ring 242k nm 2
  + arriving 110k vs D 1.35M, Fremen ring 211k): base 74% then frozen, D 1.02M -> 1.38M by g1945 while M sat 390-465k in
  muster to g2070 (`kitwait` to g2045, kit never rebought, Intel 402-470 vs 500). Built (6) worked as designed: `rej
  kill` at g2070-2080 (kd 31 vs elr 31), no flip back; not too early (M 31% of D, kit gone). Open from it (agents
  running): Harkonnen's 13 armies (Pm ~1M) sat 330 g in `gofoot` with 62 `nolaunch Annex NotEnoughArmies` and never
  joined wave 1; Built (1) did not stop the starve (Smugglers 6 `starved` + 4 `refill` of 13 at 72-199 from the ring);
  Built (5)'s three `own kit` offers were all `refused` at `tsettle` and Fremen sent Intel away (g1800, g2340) while
  short; after the switch `disrupt` did nothing (58 raid `refuse`, `ready` M 0 n 0; one Fremen Annex of Ulval lost hp
  113 -> 29, Cancel; no village taken; Atreides `fin` pace unchanged); `kd` grows ~2x the clock and jumps 31 -> 48 at
  the switch (mode `fresh`). Built (3) not exercised. The `kd` numbers are the design: `kr` = elapsed x lr / (LS - lr)
  (2.85 x elapsed at a 26% loss; kr 19 / 30 / 37 at g1860 / 1990 / 2060), kd = kr x VP_KEEP 0.8 on `run`, x VP_SAFE 1.25
  on `fresh` (the 31 -> 48 jump on a continuous kr 37 -> 39); killplan's KILL_DAYS_DIV 200 makes VP_ASM_D ~0, so a real
  `fresh` kd adds 11 x 1.25. Harkonnen's 10 s flip at g1920 read an `elr` dip 35 -> 17 -> 35 as an Atreides capture
  landed (`vheg` c1 = 0). Built (12) (3c6cff0, unrun): the capture scan runs every VH_T 30 s and left a landed village
  in its slot maps, read as overdue (lands now) on top of the +1800 already in the stock, so it counted twice for a pass
  (Atreides' village 803 landed g1910-1970, h 23500 -> 25300; Fremen / Smugglers read `elr` 36 at g1920, Harkonnen 17).
  `hegfinish._drop_landed` clears, every pass, an own / public slot whose village (map `vhv1`..`vhv3`) is now the
  faction's. Check: no `vheg` pass with `c1` 0 while `h` jumps, no `elr` dip or `disrupt` flip at a landing.
  Built (13) (aeb08bf, unrun): after wave 1 the re-muster bars were met from g1855 (Pm 1.07M vs a go bar ~1.0M; D's
  regrow 1.03M -> 1.38M was matched by ours) and the base does not regen (hp 74 to the end); only `kitwait` held the
  wave (g1855-2045, eta 724 -> 88, never rebought) while `kd` caught `elr` (`rej kill` g2070, no wave 2). Surviving ring
  armies were 0-4, so `kspent` re-arming into muster was right. Victory now posts per faction the time the kill stops
  fitting if the campaign idles (map `bckf` KILL_FIT, from `intervene` passes only), and `kit_gate` ends the wait
  (`bcamp act kitfit`, `KIT_TO` set) when min(kit ETA, wait left) + BC_KS_LEAD 150 s does not fit before it; no post
  keeps the wait. Check: `kitfit` soon after a wave on a damaged base in a tight race, wave 2 within ~150 s, no `rej
  kill` between waves, `kitwait` unchanged in a loose race. Open: a kit-less wave's damage, the BC_KS_LEAD guess, `asm`
  mode slack approximate.
  043714 `disrupt` (no code change, ~950 g = 32 days of it): the `refuse ready` rows (M 0 / n 0) are the supply budget
  (ns = nr, nh 0; the leader's nearest villages at `sd` 364-365 vs a walk `w` 213-333; disrupt holds no armies below
  level 2). The 122 `skip race` rows hit villages Atreides never forecast; its real captures (Rabnah, Birnin) were out
  of every member's reach, and its tax (fixed cadence) cannot be denied by a village take. Fremen's Ulval press dropped
  `weak` (hold 160k -> 555k; Atreides alone 725-885k vs members 326-510k). Do not re-tune the race skip or the `weak`
  gate on this log. Smugglers' Annex stall: Built (16); Harkonnen's: Built (14).
  Built (14) (a0e3f6e, unrun; drops the BC_STEP_R 450 floor 46b2f0d kept from 9c4f928): Harkonnen's 13 armies (max
  supply 150, all `gfar`) stood home g1535-1850: the pick took Tuo-Al'mah / Za-iel by the 450 floor from staging while
  the 150-supply reach is 237; `footgo` fired 3 times on a pack `K` 290-320k counting armies the claim gate refuses,
  `footsg n` stayed 0, and the P_RALLY claim (`claimx held 65`, 216 `whold`) kept the stack out of Resupply and vanilla
  Annex (62 `nolaunch NotEnoughArmies`, `nlarm` fr 13 vs id 1). `muster._village_leg` is now the one leg test of the
  pick (from staging at the largest max supply), `_ff_power`, the pack count and the claim gate; row `bcamp act mskip`
  (gl / gs / n / tgt) names a refusing gate. Check: `footsg n` > 0 within ~60 s of `footgo`, or `footx` why 4 / 5 with
  the armies freed; no repeating `nolaunch Annex NotEnoughArmies`. Open: which gate (life or leg) refused them.
  Built (15) (693ae85, unrun; refines 1392c68's LV_BLOCK): `aimod_leave`'s `LV_BLOCK` (the enemy no farther from the
  base than the army) held for every defender, so focus / micro / strike pulled marchers 250-290 out off their walk to
  the ring: Smugglers 2435 `ArmyFight` on the hero at the base (g1602), `ArmySiege` on Arrakeen from 250 out (g1606,
  g1642), fights on a Marauder 100 past the ring and an A_Demo (g1640-1646): ~150 units in 60 g, then the dry drain;
  Fremen marchers sent at A_Soldiers 100 west of the route ended in lone fights and the 11 `bcmem loss flee`. A marcher
  beyond BC_ARR_RING + BC_KS_AT of the base now judges the enemy against the leg to the go's ring point: beside the
  route it is refused (`LV_OFFROUTE`, extra walk > LV_BLOCK_X 35, a guess), on the leg it still blocks; focus's release
  no longer sends such a marcher `ArmySiege`. Wave members, ring armies, `LV_FIRE` and the worm escape unchanged.
  Check: marchers advance 5-6 / g toward `kring`, no focus `ArmyFight` / `ArmySiege` 175-300 out except on the leg,
  `loss flee` / `starved` near 0 before the ring; a real blocker within 35 of the route still fought.
  Built (16) (35da128, unrun): Smugglers' 0 Annex g381-3001 (Authority 243-250 at the end): 14 Annexation fires; 9
  ended `Invalid` g939-1950 under the denial reading (`bkden` need 149 / 175; user design, unchanged), 4 ended
  `MissingResources` g2144-2806: `tryAction` draws weighted-random over the top N and checks only the drawn village's
  cost, so Aldalus (c 410) was drawn at Authority 82 / 125 / 211 while Damwahad (c 175) was payable, and the gauge slept
  from x0.85 ~220 g after each failed fire. No army claim or reserve held it. `annex/pick.py`: with a payable candidate,
  unpayable ones leave the score map (the pressed village and goal target stay); a `MissingResources` end arms `amiss`
  and the first scan with a payable candidate lifts the gauge to GAUGE_FIRE once (row `alift`). Check: `alift` then an
  Annex `order` within seconds; no `MissingResources` end while a payable `ascore` candidate stands; one `alift` per
  arming. Built (18) (0fcccf2, unrun): `annex-keep` ranked through the valuation wrapper, whose `drop_unaffordable`
  removed the unpayable top village, so `akeep` lost it to raid / Pillage while a lesser one was annexed; its scores call
  now sets map `akrank`, under which the drop is skipped (the wake still runs; the draw still takes only a payable one).
  Check: while the top `ascore` `tgt` is unpayable and a lesser one payable, no raid / Pillage `order` on `tgt`.
  Killplan `052625` (65f0855: Built (7), (10)-(16)): Atreides won on Hegemony at g4501 (20k+ from g860; nobody else
  above 25k). Worked: (11) `starved` 0 (043714: 10 of 13); (7) Smugglers `agmove` x8, Atreides Landsraad 3 from g1534.
  Not worked: (10) 3 confirmed `own kit` offers again `tsettle refused` (`d` is a stock delta, negative once the kit
  casts or other spending eats the Intel). Not exercised: (12), (13), (15), (16) (Smugglers' 8 MissingResources ends had no
  payable candidate: Annex price 175 -> 334 vs Authority ~0.24/g). (14) partly: 11 `mskip`, all the leg gate (gs).
  Story: kill decided g940; kitwait to g1225; 3 gos aborted (`kabort` g1800 / 2285 / 2615, ring 0-5, arr 49-168k vs need
  150-190k) = ~1300 g of march-and-gather with no damage; one wave g2910-3005 (kit cast, base 99.7 -> 73.1 %, ~133 hp/g)
  ended by Atreides' Diplomatic Congresses (Peace with all three at g3000; attackers cast n 0 / `fl keep`); then all three
  `disrupt` (`rej kill`: `vheg` fin 4-7 / fr 1-3 d g3510-4490 vs a real 33 d) for 1300 g, raids `refuse ready` M 0, no
  wave 2; Harkonnen never joined (`gofoot`, `footx why 4` Authority 197 vs ~280, x51); `loss flee` Fre 33 / Smu 24
  (Atreides roaming armies hit marchers 150-250 out). Built (26) (4fb1508, unrun; narrows f3504d3): in `disrupt` g3190-
  4500 no raid started on a leader village; Fremen had 15 armies at supply 175-205, 141-232 from its land, in `refuse
  ready` ns 15 n 0 (g3410-3800): vanilla's check (>= 174) passed them, `aimod_raidsup`'s way-home term (0.7 x (in + back),
  285+) never could. A level-1 member's strike on its `vtgt` leader's own village now skips the way-home term (arrival and
  vanilla's check still bind; level 2 and neutral villages keep it). Fremen's Alifin `weak` (H 1.4-1.7M vs M 390-500k) is
  right; Harkonnen (sd 273-366, `am` 0) is geometry (foothold: Built (24)); Smugglers `am` 8-14 of `as` 36-47 is refill
  (Built (27)). Check: `raid refuse why ready` `ns` on leader villages falls, `raid start` `lib` true or
  strat Annex on leader villages, no InsufficientSupply cancels, strand / loss rows of one-way strikes. Built (28)
  (ebdeb03, unrun): `bkpress` `jn` / `jp` were 0 in all 46 rows g3490-4500 and strat never posted `press` (posts need ready
  armies); Fremen alone read `weak` (Birnin M 523-571k vs H 730-754k; Rab-Al'mon 389k vs 686k-1.07M). A leader village's
  raid candidate test, sizing, forecast gate, `jsync` wait and rank (`JOINT_PREF` x nearer) now count partners pressing it
  or walking to it (`aimod_joint` pressing=True reads launched power `jlp` until `jla`); every launch on a leader village
  records `jlv` / `jla` / `jlp`. Check: a second member's raid start on the same `tgt` within ~60 s of the first, no `weak`
  abort of the first. Open: a cold start (nobody ready) is unchanged. Built (29) (b8d7d55, unrun): Atreides at 29.3k landed nothing
  g3510-4500: Qal-ur / Aldalus / Yanit lay 440-675 from its 13 free armies (max supply 105: `trippick` drops all, vanilla
  NotEnoughArmies; `space stuck` is the scoring backoff, right); Damwahad (the village holding 29.3k) fell to Smugglers
  g3748 after `hunt abort why supply` (457 out); the reachable Tab-lab / Ulval read `sfc` 0.5-0.88 against the 1.2 bar
  (`space why fc` 31). Gate 1d's bar for an Annex whose village takes Hegemony to H_WIN is now `SIEGE_FC_FINISH` 0.75 (a
  judgment; `sfc` `bar`; `defend` still first; other captures keep 1.2, 50cb50c). Check: `sfc` `bar` 0.75 then an Annex
  order at fc 0.75-1.2. Built (30) (ce07e83, e66667c, unrun): 0 `trap` rows; the ability was asked once (g3511 Qal-ur,
  refused, reason unknown), then Qal-ur went `stuck` and `areach`-dropped and the pick moved to Fremen's Tab-lab (not
  neutral; its `space`-blocked path skipped step 4); Aranin was Pillaged by Smugglers (Devastated blocks the ability). The
  win was vanilla's own `pstart` on Damwahad g4350. Now the `areach` drop gives a neutral unreachable Annex candidate the
  ability (`annex/pannexreach.py`, one per pass) and step 4 runs on a refused launch (not `auth`) and falls back to the
  neutral village nearest the base (`pannex_fallback.py`, `checkUseAbilityOn`). Field `pa` on `areach` / `nolaunch` /
  `space` names the refusal; `pannex` gains `for`. Check: `pa` names the g3511-type refusal; `pannex` rows for unreachable
  neutral villages; no idle Authority > 300 with Influence > 200 while neutral villages stand. Agent running: the leader's own Annex stall at 29.3k. Built
  (27) (d325f79, 927952b, unrun): the member's reach test credited max supply to every army (`_arrive_gate(full=True)`)
  while the dispatch used its own supply; supply refills only at a village (vanilla's Resupply trip under 0.9, or an
  annex), so in go 1 (g1650-1785) 12 of Smugglers' 15 armies at su 93-99 % (d 988-999) were never refilled: `pmx sh` 426k
  opened the go (dropping the muster's Ashesek capture with 12 armies) and the dispatch refused them `skip refill`. The
  go's `nrch` and Pm's `sh` now credit max supply only under `BC_VAN_SUP` 0.9; above it the army is judged at its own
  supply: `gfar` (the foothold capture goes on and its annex refills) or sent. No top-up order of ours (no in-place
  refill, ~43 s round trip). Check: a stack at 90-100 % 600+ out shows `pmx` `gfar`, `footcap` / `footgo` continue, no
  `phase 2` then `nogo low`. Left: a member with some passing armies keeps its `gfar` ones idle (the muster does not run
  beside the go's march). Built (25) (fb658ba,
  unrun): the three `kabort` gos (g1800 / 2285 / 2615) left each member's armies together at `gdep` from 100-640 out, so
  they stood strung ~480 along the route; the defenders (0.4-0.6M) met the leading armies alone at the hops (`retreat` raw
  0-33, 12 of 12 / 17 of 18 marchers fled), `onring` n 1 against floors 170-193k. Go 2 held 218k against a 170k floor
  until it melted to 0 (melt needed the Da bar). Each army now leaves at the due less its own walk (`zdp`; a marcher or an
  army on the ring keeps `gdep`), so the stack converges on the route; a ring at the floor melts like one at the Da bar
  (narrows 2f76ae6); the `late` bar covers only members whose stack left (narrows 240fea0; Harkonnen's ready Zay-dak stack
  sat out g2530-2905). Its test pinned which rings commit and was cut to a run check (68bb0ef). Check: `approach` `left`
  ~0 per army, `onring` n growing, few `loss flee` in the first 60 s, `kstrike why melt` at ring >= floor, `skip late`
  only for members with `approach` rows. Open: Smugglers' 12 armies `skip refill` at su 99 (gfar test at max supply
  passes, dispatch refuses; check `pmx` vs `skip refill`). Built (24) (a59c4fd, unrun): Harkonnen was not Authority-bound: all 51 `footx` why 4 had `nc` 0
  (no candidate; the Authority-bound rows were Smugglers'). From Hal-Al'fir (628) the villages in reach (max supply
  130-185, reach 222-337) were Fremen's; after Zay-dak (g2237, 533) the base sat at the reach's edge; Za-iel (leader's,
  446, 273 from staging) missed BC_STEP_GAIN 150 by 63. A village under the step gain is now a step when its capture puts
  the base in reach and the staging does not (`_foot_reach`). Check: `footcap` step / `rch` true, `footgo`, `footsg` n > 0,
  `pmx` `gfar` falling. go.py's `late` rule kept the ready Zay-dak stack (supply 100, life 100) out g2530-2905 while vanilla
  used almost none of it (3 Military vs 15 Patrol orders): sent to the go agent. Built (23) (b821c34, unrun; follow-up of Built (10)): `tsettle` still read a stock delta (d 31 / -24 /
  -405 on offers with `dans confirm r 1`); the follow-up now reads the engine's answer, the sender's last `TradeAccepted` /
  `TradeDeclined` alert for the partner (`implConfirmTrade` / `implRefuseTrade`), row `src` 1 / 2, 0 when no alert was
  left and the `tpw` stock reading decided. Check: `tsettle` `src` 1 / 2 matching `dans`; if `src` 0 is common, the `dans`
  wrapper (`dipobs.py`) should post the outcome. Built (22) (2a347ba, unrun): `fin0` read the real window (23 d at g3810), but the
  published `fin` read 4-7 g3810-4490 because guess slot `c1` (never ordered: `lq` 0, `nolaunch Annex NotEnoughArmies` on
  Qal-ur; VH_GUESS_LAG_WIN 3 d assumes the faction pushes the winning capture) kept reading 1-3 d; the g3510 forecast of
  8 d failed on an unforeseeable village loss (29361 -> 28582). `hegfinish` tracks days since the last public capture
  (map `vhact`: `vhown` count rose, or a running Annex occupation) and a guess slot's lag is max(VH_GUESS_LAG / _WIN,
  idle); `vheg` `ix`. Check: `ix` grows 1 / day with `lq` 0, `fin` = min(`fin0`, `c1` + max(lag, `ix`)). Open: the first
  ~10 d after a capture still read optimistic (~11 vs 23); Atreides' own Annex stall (`NotEnoughArmies` on a village the
  model says an army can siege). Built (20) (d4bf3db, unrun): (1) the Diplomatic Congresses scoring was right (cgs -1 vs
  cgr -18), but Atreides stood 343 v 56 after paying 280 and each member needed ~290 against caps 200 / 239 / 250, so all
  kept (`fl keep`); `councilpool.emit_cg_share` lets the at-war pool that has not voted (`pl` / `nd`, the deny pool's
  CN_VOTED / defector checks) pay an equal share, at least what the others cannot carry, at most its cap (`fl pool`;
  short caps still keep). (2) The wars came back (g3315-3340), but the observed-pace clock aged through the forced peace
  (kd 8 -> 17 -> 29, base still 73 %, elr 14) and `rej kill` dropped the plan to `disrupt` at g3190; `victory.py`'s clock
  now stands still while we are at peace with the stored target (extends 3c4ed40). Check: `cnact` DiplomaticCongresses
  `fl pool` `nd` > 0; `vplan` stays `intervene` through a forced peace; `bcgo` on the base after the wars return.
  Pushed 08cb694 (checked, unrun live): Built (29), (30), (g5b), (g4b), (cg3).
  Killplan 070433 (e59a4c7: Built 19-28, log `20261218-061533-5df3d8a7-74aa61172a.log`): Fremen won on Hegemony at
  g4076 (g4000: Fremen 28.9k, Atreides 28.6k, Harkonnen 21.1k, Smugglers 21.5k). One base-kill go all match (Fremen 12 +
  Harkonnen 3, g2485-2800): the Fremen stack walked as one clump ((21) worked: `loss flee` 0 vs 12 and 18 before; (25)
  worked for Fremen: 4 departure batches, `approach` left 66 -> 6, `onring` n 2 -> 7), then waited ~50 g on the ring while
  5 of 12 starved to su 16-24 (`skip refill`; (19)'s check failed: the cause is the ring wait, 0 `wflee`), committed
  275k vs D 1.19M by `arrive` at the floor, rotated out one by one at hp 35-77 (`rotate.py`), base hp 93, `kspent`; vplan
  `rej kill` (kd 70) g2860, no second wave. Harkonnen's 3 armies arrived alone 240 east and fled ((25) failed for them).
  bkill kept Atreides as target until g4030 although `soon` was Fremen from g3700 (SWITCH_RATIO 0.6); Harkonnen and
  Smugglers raided Atreides villages to the end, 0 starts on Fremen. (22): `ix` resets on captures, but `fin` 31 d vs 7 d
  real at g3870. (23) failed: `src` 0 on all 12 rows (the alert is never read; `dipobs.py` must post it). (24) not
  exercised and its premise is wrong: 11 of 14 Harkonnen `footx` why 4 had nc 1-2 with ncost = nc (Authority-bound, au
  33-178 vs 204-337). (26) partly: 4 `raid start` on leader villages (0 before), all cancelled (`build_raid` self-stop,
  `unitMicroManagement` after retreat, forced peace); Harkonnen still refused 45 of 59 `ready`. (27) not exercised
  (Smugglers never in a go). (28) partly: `jn`/`jp` > 0 in 13 of 62 `bkpress`, no second starter. (20) not exercised (no
  Diplomatic Congresses, no forced peace on the plan's fighters). Idle: Harkonnen 20.1k g3130 -> end, 12 armies, Authority
  154 -> 382 unspent, 0 raid starts; Atreides 25.8k g2200-4000, broke (au 41-262), 118 `space Annex stuck`, gate 1d fc
  24-80. Landsraad: ~440 Influence lost on 6 paid ballots; Smugglers / Harkonnen sold Influence to Fremen 7 times (it won
  C5 / C6 with it). Atreides' forced peace on Smugglers (g2620) ended their 15-army siege of Aldalus for 300 g.
  Built (31) (675967c, unrun): the late retarget was not SWITCH_RATIO (non-hegemony routes only) but the overtake rule
  (277d06e) comparing Hegemony, not finishes: Fremen 25.3k at 27-31 d vs the sitting Atreides 25.8k at 35-44 d from
  g3500. Now a `heg_contender` whose Hegemony finish is strictly the nearest, <= NEAR_D 45 d and <= NEAR_RATIO 0.75 x the
  leader's days replaces it after LEAD_CONFIRM (keep band 0.75-1.33; far days as in killplan 231522 stay out). Would have
  named Fremen ~g3690. Check: `bkill act leader` for a contender that is not the `vheg` top, no flips inside the band,
  `raid start` on the new leader's villages after.
  Built (32) (a1731d8, unrun): `victory.py`'s observed kill pace had no minimum, so one 7% wave read as a pace (`kd` 14
  -> 36 -> 70 with idle days, `rej kill` g2860 -> `disrupt`, the muster paused as `BC_STALE` to g3940). Under
  VP_OBS_MIN 0.25 of the base taken the prior stays plus the idle days since first damage (`KILL_FIT` slack the same);
  keeps ce3e699 / 3c4ed40 / d4bf3db. Check: `vplan` stays `intervene` after the first `kspent`, `kd` ~+1 per idle day, a
  second `kstrike` follows.
  Built (33) (a6afd4b, unrun): `pressready._camp_live` was peace-blind (another member's `bcseen` stamp kept it live), so
  Smugglers' 18 armies skipped neutrals `rcamp` for the whole forced truce g2620-2925. A member at peace with the target
  is live only in the BC_NP_BACK recall window. Check: `rcamp` rows stop while `left` > 90 g, pillage / Annex orders on
  neutrals, `nowar` staging in the window. Follow-up 4329171: one helper `pressready._np_released` serves `_camp_live` and
  raidlaunch's race block, so at peace (outside the window) neutrals are not skipped `race` either; no Annex pick reads
  the hold. Check: no `rcamp` / `race` skips while `left` > 90 g.
  Built (34) (6b0cd8d, unrun; narrows 2a347ba for multi-capture closes): `vheg` `fin` 31 d vs 7 d real came from guess
  slots lagged by `ix` 19 and spaced VH_ORDER_GAP 10.7 d while all three villages were needed (lq 0, orders marching). When
  the public slots close the gap together but none alone, each lags VH_GUESS_LAG_WIN 3 d with no `ix` floor or gap (g3870
  -> ~7 d). Check: such `vheg` rows read ~max(c)+3; a stalled faction showing a false 5-7 d alarm would need a 2nd signal.
  Built (35) (f1e4358, unrun): `pressready._launch_ready` priced the whole straight army-to-village line (Harkonnen
  Zay-dak dm 235-288, sd 146: 164-200 supply, `refuse ready` ns = nr all game); it now charges only the leg off our land
  (army-to-land + village-to-land) as vsup.py does (GENERAL.md:184). Also moves strat's press pick / keep. Check: `refuse
  ready` ns < nr, `raid start`, no new `InsufficientSupply`. Built (24): premise held only in 052625; here Harkonnen's
  `footx` why 4 were Authority-bound; the step rule stays (unexercised).
  Built (36) (70850b0, unrun): the bkcamp pass ended at the level gate for disrupt (level 1) members, so Harkonnen's
  foothold / step Annex never ran after g3050 (Authority 178 -> 382 unspent; vanilla's Annex of Qadram / Run-riyah /
  Kul-Al'nin `NotEnoughArmies` / `areach` n 4: vsup's 0.7 x max supply is under the path cost 370+ off land). A level-1
  member now runs the attrition capture (`lo`, ph 0: no numbers, phase, staging or go). Check: level-1 `footx` /
  `footcap` / `footann` / `footgo` rows, no `go` / `strike` for level 1. Open: the engine test behind NotEnoughArmies.
  Leader-village raids (070433): Tab-lab `weak` abort g2889 and the Zay-dak fight retreat (their side ~805k vs our
  ~384k) were right stops; Aldalus was liberated g3278 (order 52502 Success); Kul-Al'nin is neutral. Faults: the launch
  forecast read Atreides at 335k / 270k vs ~830k on contact (raidlaunch), and Aldalus g2200 was cancelled 1.5 g after
  start `wfail InsufficientSupply` (min sup 128, ld 147: vanilla's cost > 0.7 x 128 vs our price ~77; vsup / world
  `build_raidsup`). 52df87b: `raid abort why=weak` logs `fo` / `ft`. Agent on both faults.
  Built (37) (8e9db05, unrun): Atreides 25.8k g2200-4000 was Authority-bound (8 / day, ~1 village per 750 g, all spent:
  Tab-lab, `pstart` Sha-Al'sud, Aldalus) and lost Aldalus g3278 to Smugglers' 16-army Liberate (-1800; without it ~30k by
  g4050). `afocus` named the counted Aegnih / Birnin (`why heg`) but its x1.5 lean (`AFOC_W`, e841bd8) left them at sc
  32-90 vs Ulval 500-597, refused by gate 1d (fc 0.33-0.88) every scan, so neither the armies (supply) nor step 4 ever
  asked them. A counted-slot focus now leads (`hi` 1, `build_goal_lead`); vanilla-score focus stays a lean. Check:
  `afocus set heg`, `gfx lead`, the pick / `pannex` on the slot village. The 118 `space Annex stuck` rows were g230-1670.
  Built (38) (fba3332, unrun): the 070433 wave went in with 7 of 12. The 5 slow armies (east group, ~710 walked, su 81 ->
  16-24 %) were still walking, not waiting: go.py counted them by the ENTRY gate (`_ready_gate refill=True`: a 30 s ring
  fight + worm hold on top of the walk), so `arr` fell 406k -> 35k, `arrive` fired at ring 275k, and raze.py refused them
  `skip refill`. Go marchers are now counted (go.py `gr_mk`) and dispatched (raze.py `dr_ent`) by the march gate
  (`bks.march_member`), non-marchers keep the entry gate. The 30-65 s ring spread: `aimod_rlen(army, base)` routed to the
  base's zone while the movers walk to the ring point's (far side): west est ~31 s walked 61, east est 61-66 walked ~125;
  `travel.build_rlen` with `near` > 0 now routes to the ring point's zone (`bcsrx` / `bcsry`) + its distance to the base
  (Harkonnen's detachment shared the error). Rotation was right (7 `rot out` at hp 31-37 < ROT_LIFE 0.40, all healed and
  released). Check: no `skip refill` for `bcmem` members on the ring, wave K near A, `onring` n 12 within ~20 s, `approach`
  `left` ~0 at arrival, `walk` = the observed time.
  Built (39) (8856f73, unrun): (1) `tsettle` `src` 0: the engine does add TradeAccepted to the sender, the cause of the
  missed alert was not found; the alert scan is gone, `dipobs.build_dip_answer` posts each bot answer by sender (maps
  `tans` / `tansf`: confirm with Success = accepted, refuse / expiry = declined, cancel nothing), `tsettle` reads it for
  the stored partner and clears it; the send path clears it at the pending record. (2) Influence to the winner: the
  funding gate (`_leader_gate`) blocked only `vtgt`; it now also blocks the State-wide `soon` faction within SOON_FEED_D
  40 d (4 of the 7 sales to Fremen were at `soon` 26-30 d), same response / FEED rules. Check: `src` 1 / 2 matching the
  `dans` rows; no Influence / Spice sale to `soon` within 40 d from an intervene / disrupt / deny faction (`dlead`).
  Built (40) (c174fbb, unrun): Aldalus (1800 Hegemony) fell to Smugglers' 16-army Liberate (order 52502, g3032-3278)
  while Atreides had 12 armies and ~1M within reach: `dhope` g3080 (M 404k / H 455k = 0.89 < DEF_HOPE_IN 1.0), `rally
  race late` g3082 (628k / 713k) and g3172 (779k / 1.10M), `giveup` both; no Defense order ever went to it. Our code:
  every defence bar was a flat 1.0 whatever the village is worth. `aimod_stake` (rules/vheg.py: 1 / (1 + DEF_STAKE_K x
  vheg weight), floor DEF_STAKE_FLOOR 0.5; a plain village stays 1.0) scales DEF_HOPE_IN / COMMIT (defend.py), the
  rally's race / here / cap / timeout tests (rally.py) and DEF_GATE (heal/picks.py). Check: a besieged special-region
  village shows `rally act race` / `commit` / `here` at forecasts 0.5-1.0 and a Defense order instead of `giveup`, no
  `dhope` above 0.5; whether armies 500 away arrive before the siege ends (`rem`).
  Built (41) (b8d9b9d, unrun): (1) the leader-raid launch read Atreides 270k (Zay-dak g3500) vs 806k at first contact
  (`sact` g3562): their side counted hostile armies within RAID_FC_T 75 x CONTEST_SPD (450) and a 640k blob stood 493-542
  out. The launch's last forecast gate and the walking `weak` abort now use RAID_FC_T_OWN 150 (the forecast's 900 cap)
  against an owned village (`raid_fc_window`, raidlaunch.py); neutral villages keep 75. Expect fewer leader raids until
  stacks are bigger. (2) Aldalus g2200 `wfail InsufficientSupply`: vanilla prices each army's own itinerary, army ->
  rally slot -> target (`fillArmySteps` / `estimateSupplyCost`, cost > 0.7 x supply); `_vsup_walk` priced only the slot ->
  target leg. `build_vsup_core(cx, land)` adds the army -> rally leg off our land (SUP_U x VSUP_PATH) beyond RALLY_NONE_R.
  `wfail` logs `cst` / `cap` (maps `vsq` / `vsk`). Check: `raid refuse why fc` near the contact numbers, a leader raid
  start followed by contact, any `wfail InsufficientSupply` with `cst` <= `cap` = still under-priced (vanilla cap / 0.7).
  8161935: Built (36)'s level-1 path left 56 registers unassigned for bcheck; it now sets every one the skipped sections hand on.
  Govlead `065454` on 9dd393f (Built 29, 30, g5b, g4b, cg3): ended on time (g5280). Only the Political win is on
  (`allowVictories`): `vplan` / `bkill` none all game, no `vheg`. (g5b) no flip cycle (`cnobj` only the seed rows), but
  Harkonnen, the only eligible (cap 1200), read hopeless against 3 x 1200 from g241, never pursued, and lost its charter
  at C7 g4203 (CouncilSpeaker 1240 v 1419): no DuneGovernor ballot all game. With equal caps every candidate is poorer than
  the others together, so nobody ever pursues the Governor. User: a Governor or charter resolution is picked for a
  council only if factions spend Influence on it in the Landsraad beforehand; no `invest` row all game (agent: verify,
  document in GENERAL.md / AI-POLICY, build). Agent (77a8c24): the rule is the engine's (`chooseNextCharter`: the one
  charter slot goes to the highest invested score, min 50) and is now in GENERAL.md / AI-POLICY; `_drop_hopeless` (g5b)
  stands (033747 / 050737: pooled deniers beat a poorer pursuer; the test reads the others' current usable votes, so the
  route opens when they spend down); C7 rightly not outbid. Scenario `govopen` (the others start at Influence 0) runs the
  invest -> agenda -> ballot chain: check `cnobj pursue` `tg` > 0, `cnact invest` before C1, DuneGovernor in `cnr` C1-C3,
  no 240 s flip. All four sat at the Influence cap all game: Built (48).
  (g4b) held: 17 `lost`, none where the dropped side won.
  (cg3) not clean: C8 Diplomatic Congresses 579 v 575, Smugglers 520 for Fremen and Fremen 530 for Smugglers (each the
  other's backer and rival; `ld` 1609 vs n 520). (29) not exercised (`sfc` bar 1 all game: no Hegemony route).
  Built (cg4) (c0b9c4a, unrun): at C8 Smugglers voted first against Atreides, who had not placed (`ld` 1609 = its uncast
  stock + later free votes), paid 280 Influence for n 520 as a pool share, counting on Fremen; Fremen scored its own win
  -48 (ends its three wars) vs Smugglers' -16 and backed Smugglers (579 v 575); each sizing was locally right. `council.py`
  pays no pool share while the rival's own votes to come (`ldp`, before `_later_free`) exceed CN_TENT_MARGIN: `fl keep`,
  the last voter decides (d4bf3db's 052625 pool faced placed votes, still pooled). Check: no `fl pool` against an
  unplaced rival, no Influence spent on a lost Diplomatic Congresses ballot.
  (30) one `pannex` Success (Atreides Qal-ur g4600), Atreides Authority-bound; Fremen / Harkonnen / Smugglers probe
  PeacefullyAnnex (Atreides-only) and log `pa Invalid` 12-58 times: Built (42) (6cc3edf, unrun) `common._pannex_holder`
  gates both probes on the engine's `AbilityManager.isAbilityForFaction` over `Data.ability.byId['PeacefullyAnnex']`
  (`onlyForFactions` [Atreides]; no faction name in code); check no `pa Invalid` for non-holders, Atreides `pa` / `pannex` as before. Traps: the `tsettle` alert scan cast param 0
  before the kind filter; the scan is gone since 8856f73. Race: Fremen 20.1k g3000 -> 25.2k end, sat at Authority 500
  g3960-5200 with 13-18 armies, `sfc` fc 130-313 on five enemy villages, every try `nolaunch NotEnoughArmies` / `space
  stuck` (`trippick` sup ~105 vs 143-645 away; agent). Atreides 21.3k, Smugglers 17.5k, Harkonnen 15.8k.
  Govlead `054923` (db599e7: g4, g5, 8b, 17, 18): ended on time (g5633), HEALTH OK; nobody held the Governor seat (the
  charter never reached an agenda). (8b) worked: 0 `checkRegroupOrder` stops on 696 Defense orders. (g4) worked on free
  ballots and hopeless drops (13 `lost`, none free) but 3 paid ballots were lost, ~2010 Influence (050737: ~510):
  Atreides C2 1200 (1367 v 1393; the last committer Harkonnen cut 1430 -> 1390 and won by 26; Atreides saw 1433 and kept),
  Smugglers C7 Diplomatic Congresses 680 (799 v 801: the backed candidate Atreides cast its 10 free votes the other way;
  `ld` did not count it), Harkonnen C9 130 (first committer, outbid). (g5) partly: `block` clicks 144 -> 11 (~55
  Influence), but a 240 s `pursue/wait` -> `none` -> `deny` / `watch` cycle ran ~20 times per faction (the drop covers only a
  current `bkl` leader; the others' 30 s deny windows reserve 1200 each early) and three factions idled at the 1200 cap in
  C1-C3. (17) not exercised; (18) no failure (8 Pillage, none on the top `ascore` village). (g5 cycle: Built (g5b).)
  Built (g4b) (80cf4e1, unrun; narrows fb66d0b / d810fe1 / 38eac7e): `emit_lost_drop` credited the trailing ballot with
  `topup` room although `topup` runs only when nobody can still commit (`pnd` 0), and `_pending` credited a placed rival
  backing the other choice to our side, so Atreides' C2 1300 (1200 paid) was kept at 1367 v 1433. Now `_pending(...,
  mine_c)` skips such a rival's votes (still counted in `pend`) and the room credit is 0 while `pnd` > 0. Check: `lost` for
  a paid ballot trailing a placed later committer, no `lost` where the dropped side wins, `topup` rows as before. Open: a
  first mover outbid by an unplaced faction (C9; counting an unplaced bank repeats 042317); a placed rival's answer bound
  (CN_TENT_MARGIN 30 vs its `topup` 60). Built (cg3) (e4aee47, unrun): C7 Diplomatic Congresses, Smugglers backed
  Atreides with 730 (680 paid) against 791; the backed candidate, uncommitted, cast its 10 free votes for the rival (801 v
  799). `council.py`'s `need` counted only the rival faction's votes left, none when the rival was us; `ballotviews.
  _later_free` adds every uncommitted faction's unplaced free votes (`getFreeVotes` minus placed; not us, not the rival's
  faction) to `ldr` (a candidate may vote for another; paid votes stay unpooled, 114800). Check: Diplomatic Congresses
  `cnact` `n` covers the rival tally plus later free votes, or `fl keep`; no council lost by fewer than those. Open: Harkonnen Defense orders cancelled by `unitMicroManagement` within 1 s (56 times; vanilla?).
  Govlead `050737` (7ddf05e: g1 / g2 / g3, Built (7), (8), (9)): ended on time, no trap. No Governor ballot all game:
  Harkonnen's Governor charter rose 51 -> 119 (C5-C9) with no click, and the three deniers clicked another charter above
  it every council (144 `block` clicks = 1435 Influence; C9 121 vs 119). g3 worked (Harkonnen `rsv` 0, stock never at
  the cap, every ballot won). g1 / g2 / (9) not exercised. Influence lost on ballots ~510 (042317 ~10), and free ballots
  dropped. Built (g4) (38eac7e, unrun; narrows fb66d0b / d810fe1): `lost` skips a free ballot before the hopeless test
  (it ran after it); `_answer` counts only factions that commit after us (`build_council_commit` order: council number mod
  faction count, cyclic; a human always) and a placed rival at most CN_TENT_MARGIN; fb66d0b's leading-ballot keep is
  removed (the answer is no longer a whole bank; 050737 C8 Fremen kept a leading 410 paid and lost 453 v 482); the room
  credit is capped at CN_TOPUP_MAX; `lost` runs again after `trim` (C6 Atreides kept 200, 100 paid). Check: no `lost` on
  free votes, no paid ballot left behind in `cnr`, no `lost` where the dropped side ends up winning (042317's failure).
  Built (8b) (245ebfa, unrun): Built (8) did not hold (Defense orders 47065, 62918
  cancelled 3 s into Regroup, 63101, 95302): the stall clock is per army and written only when it moves, so an army that
  joins an order keeps the clock of its earlier fight; strike pass 1b now sets it when an army appears in an order
  (Waiting..Regroup, map `rgo`) and every tick while a Regroup army fights. Check: no `stop src checkRegroupOrder` on a
  Defense within 10 s of its `order` row. Built (17) (44772f9, unrun): 62918 / 63101 were a prio-10 main-base Defense on
  ONE neutral Rebels army (hp 50 -> 11 %) walking into Arrakeen's fire; vanilla took the 11 armies idle ~530 away at
  Zay-dak (a won fight: `wzb` raw 145 v Fremen 34, Fremen's annex siege failed g3756.7) for an ~85 s march against a ~17 s
  threat. `heal/picks.py` now drops every army beyond LOCAL of the base when `base_raiders_only` holds (marchers keep
  Built (9) and `home_late`), row `bcmem keep why raiders`; any faction at the base keeps take-everyone. Check: a Rebels
  walk-in takes only home armies; a faction army within LOCAL still pulls far armies. Harkonnen's no-click is right (415ece9, docs only): g3's hopeless test held it (`tg` 0); a last-pass
  volley (~110 clicks) would beat the lock leads (215 v 51, 254 v 67, 279 v 104) for 880-940 Influence, but its 1230
  usable votes at C9 were under each denier alone (1507 / 1524 / 1470) and clicks are paid win or lose. Built (g5)
  (f5b18e9, unrun; extends 8fb0519 / f7e2124): `councilobj._drop_hopeless` removes the `cnfin` entry of an eligible
  non-governor `bkl` leader whose best bank (cap + vote income) is under the others' summed usable votes + tie-breaker +
  CN_PURSUE_MARGIN + 1: no Governor route, no `deny` / `watch` / `block` against it, it plays `clear`. Built (g5b)
  (4cc7f87, unrun; drops g5's `bkl` condition): in 054923 the leader-only drop cycled Harkonnen (250-300 Influence vs
  3600+) ~20 times at 240 s (crowned on its Governor ETA -> entry dropped -> uncrowned -> others `deny` 30 s with 1200
  reserves -> `pursue/wait` again); every eligible non-governor is now judged, leader or not. Check: no `cnobj` flip loop,
  no `deny` / `block` / want=1200 `trim` against a faction poorer than all others, a richer one still `pursue` / `deny`. Built (7) checked (36a3cfc,
  comments / docs only): `opag la` is the count before each pick inside the reroll (0 is its unassign), every pass ends
  with 2 on Landsraad; Atreides' level read 1 g124, 2 g308, 3 g920-4636, then 2 to the end, never under 2 after g308,
  MCeaseFire `held`; the level climbs ~150 s per step (`getInfiltrationIncrease`). The 3 `agmove` (g4621 / 5404 / 5431)
  each restored a lost Landsraad agent (cause unproven: Sietch alliance or random loss). The others' decay is the steer.
  Built (10) (c467d4e, unrun; the follow-up of 1c1cd79's goods pass): the three `own kit` offers read `tsettle refused`
  though each had `dans confirm r 1`: the pending follow-up (`trade.py`) compared the Spice stock with the ask resource's
  base. It now reads the offer's ask row (map `tpw`, set at the send), so `_accept`'s refusal counts are not inflated. The
  preparer gave Intel away while saving the kit (230 Intel for 500 Solari at g1800 / g2340, the kit need held by
  TR_RETRY): the reserve posts the quote in map `bckk` and both gives (`_pick_give`, the tax give, `kit_extra`) keep
  Intel up to it. The asks stay capped at partner Intel above TR_KEEP_INTEL (10 / 5 / 140 of 289 / 5 / 239): the
  remaining limit on pooling. Check: `tsettle` matches `dans`, no preparer Intel `tsend` while the reserve stands,
  Intel at 500 before each wave.
  Built (11) (66c9ca4, unrun; narrows cd6f526 and Built (1)): 043714's Smugglers marchers (10 of 13 `bcmem loss
  starved` / `refill` 72-199 from the ring at ~20% supply, 75% life) had left at 100% but lost ~40 g to worm flees
  (g1619, g1647) and focus ArmyFight / ArmySiege detours (g1602-1646), which the straight-line SUP_U never charges; the
  pull (floor BC_DEP_LIFE 0.6, the entry floor, zero slack) then sent them to vanilla Resupply 400+ away. `refill` is the
  wave loop's knock-on. A marcher is now pulled only while its way back to our land (`aimod_ndland` x the route detour)
  is shorter than the walk still ahead; nearer the ring it walks on; dying (< LIFE_CRIT) still releases. Check:
  `starved` near 0 within 200 of the ring, ring n growing, no `dying` spike. Built (19) (c2af5b5, unrun): the departure
  estimate charges the worm hold: 043714 / 040226 Smugglers marchers ran 3.0-3.7 toward the base vs 4.4-4.8 clean, ~28 s
  (~47 supply) behind at the ring, 1-3 `wflee` each, 21-23 s median flee -> next Move (WORM_HOLD 20); the route avoids
  worm ground only at hop zones (`rhop` `md` 23 of 29). `aimod_rlenw` adds RLEN_WORM_D (~95) once when the army's zone, a
  hop zone or a leg midpoint has worm activity; `_arrive_gate(route=True)` and `_village_leg` read it. Focus costs no
  measurable rate (3.9-5.3), no term. Check: `starved` / `refill` near 0 within 200 of the ring, no `gfar` stall from
  over-refusal. Open (live): flee displacement and repeat flees (~8 of the 28 s). Built (21) (861eb99, unrun; corrects
  9ee6e6c): Fremen's 12 `bcmem loss flee` in 043714 (18 of 25 in 052625) were a stack thrown away: Atreides' home blob
  (16-20 armies, 770k) met a column strung 200+ long, and armies fled one by one to Arn-Al'nit. `_rt_march` raised the
  balance linearly by (tot+they)/tot, while the engine's balance (`HPowerScore.computeAgainst`: sum potential x sum
  health x count^1.8) is n^3.8 for equal armies (rows: raw 23 = ~10 of 14 vs 14; stacks of 10-14 read st 33-46). The
  raise is now ratio^MARCH_LAW (2 + data ArmyLengthFactor). Check: `mbal` st over 65 for nm 8+, far fewer `loss flee` on
  70-100 % hp marchers. Open (live): mixed-size stacks overstate the exponent; lone arrivals at raw 0 still flee; the
  column's strung length (dispatch spacing).
  Built (7) (6c982a4, unrun; overturns the `agkick` reroll of 949e117 / f3604af): 040226 ran Insane (BestCount 1, 300 s
  reroll); by decompile the reroll unassigns all and re-picks one per agent with the top score, so the steer should have
  given Landsraad 2, yet it read 1 and 11 forced rerolls changed nothing (per-category agent counts were never logged).
  `agent-kick` now moves one agent onto Landsraad (`Spying.getRandomAgentInAssignment` + `Agent.assign`) for Atreides and
  the kit preparer while fewer than min(2, slots) are on it, donors CounterIntel, then surplus Field / Choam / SpaceGuild;
  row `agmove` (f, src, n); `opag` gains `la`. Check: `agmove` n=2, `ophold` `inf` `ILandsraad` 2 through each reroll,
  `MCeaseFire` held, `opcfb` on the besieged base. Open: if `la` is 2 right after a pass and the level still falls, look
  at a Sietch alliance or HEffect unassigns. Micro flee
  dither (c521a61, unrun): Atreides #2178's Flee point was 3-6 from the army, inside FLEE_ARRIVE_R 20, so `flee_owned`
  released it at once and vanilla's Attack / Flee / Idle cycled every ~1.5 s; `_flee_pre` now skips a Flee point
  already reached (`fskip`), so a winning fight goes on and a far Flee call still goes through. Check: `fskip` for the
  army, no `dact` Move within 20 of it, no 1.5 s cycle; a lost fight still gets its far Move.
- Killplan `231522` (3aa49fd): Atreides Hegemony win g4406, Arrakeen 100 -> 89% (221611: 99 -> 4%). One strike g1630
  (Harkonnen alone at the `need` floor, Smugglers in `gofoot`); the Birnin denial (g2795) made Fremen leader on `fin`
  at g3070: truces with Atreides, wars among members, Atreides leader again g3510; then 900 s in phase 0 (Pm 0.8 of the
  1.2 x Da bar while 1.3-1.6M sat `gfar`; Harkonnen `footx why 4`, Authority spent on Hal-Al'fir / Gdak; Smugglers
  `why 5`, a 14-army Pillage of Run-riyah g3870); nobody sieged an Atreides village after g3510.
  Arrival by life (a3108ff, cd6f526, unrun): `_arrive_gate` projects the dry walk (supply - SUP_U x leg - BC_ARR_FIGHT_S
  ring drain; each 50 short costs a day's max health) against BC_DEP_LIFE (BC_ARR_LIFE_DMG on a damaged base), and the
  go's marcher test, the raze wave and the sweep's `starved` read the same projection (count / send / pull agree;
  overturns 43b2ab7's 0.5 / 0.15 supply share). A foothold hold ends at GO_DUE - walk; the due adds the pack's
  BC_FF_GO_T left. Rows: Harkonnen g3510 `pmx gfar 342k pmo 0` (~770 out, ms 160), Smugglers g3805-4300 `gfar`
  664-967k (~856 out, ms 200): both walk 1-2 days dry, so the gate still refuses them (needs a foothold: `footx why 4`
  Authority 131 vs ~280, `why 5` pb 165k vs pn 1.5M). Open: heal/picks, heal/retreat read DR_HOLD_SUP; BC_ARR_FIGHT_S
  30 and 0.4 are guesses. Check: `pmx` for near-edge members, no `starved` loss for admitted walkers, `approach` left ~0.
  Race denial (2d945da, unrun): Harkonnen / Smugglers were level 2 (own finish 84-129 d vs the leader's 36) and spent
  on own-score picks: vanilla's Annex of Hal-Al'fir (g3264, au 456, while `ascore` favoured Gdak) and Gdak (g3789, after
  the denial reading lapsed: au 185 vs cm 309, DEN_SAVE_FRAC); Smugglers' `raid.py` pillaged Aldalus (no step toward
  Atreides). Now with no fresh reading a level-2 member at war with the leader keeps RACE_REF 275 (guess from `footx`
  cm) as the need in the annex drop (`bkden` rd 0), and `raid.py` skips a neutral Pillage that is no step toward a
  leader village (`raid skip why race`). Pillage is no denial (a Devastated village stays owned, its workshop runs, and
  it blocks partners' Annex 20 days). Both follow-ups were built later (checked, no change): no Pillage press on a leader
  village (07074f1: Annex, else Liberate, else no press; aedb302: out of range waits on raid's ready force); RACE_REF 275
  is only the first-pricing fallback, `bks.foot_cost` (b9811a5) is the need once a foothold is priced. Check: no `strat`
  `mode pillage` on a leader village, `bkpress` `wr` while the force is short, `bkden` `need` = the `footx` cm; `bkden`
  rd 0, `raid skip why race`, Harkonnen `au` growing toward `footx` cm.
  Foothold reach (b9811a5, unrun): muster posts a persistent foothold cost (`bks.FOOT_COST`, `bcfco`) wherever it
  prices one; the annex race need reads it (RACE_REF only until first priced). Heal / retreat (`bc_go`, `dk_hold`, the
  short loop) read the march record for a protected marcher instead of DR_HOLD_SUP. Findings, no change: `footx why
  5` `pn` = BC_FF_K x (hostile armies within 250 + 150k), located right (Smugglers g3800-3970 pb 75-722k with 3-14 of 15
  armies busy vs pn 0.79-1.5M; Harkonnen g2650 pb 289k vs pn 291k); Supply Drop is bought / cast / credited but cuts
  only ~75 supply of the dry leg. Open (needs the race fix live first: Smugglers' armies were busy pillaging): count
  coalition partners' power at the foothold village in `pb`. Check: `bkden` rd 1 through the lapse, no Annex paid
  under the foothold cost, no heal pull on a marcher the sweep holds.
  Leader villages never pillaged (07074f1, unrun): `strat.py` press mode Annex, else Liberate on a plan-leader village
  (available, payable), else no press; `raid.py` liberates any plan-leader village; `annex/scoring.py` drops vanilla
  Pillage candidates of the leader (overturns the baseline's x BK_PIL; evidence: the Crafts Workshop decompile).
  Harkonnen's four `mode pillage` presses on Tuo-Al'mah (g3860-4370) were all `weak`: H 207k + C 115k + Mi 41k vs a
  ready M 63-80k (1 of 13 armies passed `raidsup`). Check: no Pillage order on a leader village, `raid` `lib` true.
  Press pick readiness (aedb302, unrun): a leader village out of Annex supply range (raid-only) is pressed only when
  ready power + cover + the credit of members pressing it >= h x RAID_OWNED_FAR / terrain (raid's whole-side test);
  Harkonnen's presses took 249k of Fremen's posted, never-pressed power as credit. Else it waits (`bkpress` `wr`) on
  ready armies or a partner pressing. Overturns the pick half of ad53a48 for out-of-range villages. Check: no `strat
  drop weak` age 10 on a leader village; a press starts with `jp` only from pressing partners.
  Leader flip (277d06e, unrun): at g3040 a tax put Fremen 314 ahead (23714 vs 23400; finish 73 vs 97 d, Atreides'
  inflated by our Birnin Annex) and `ot_k` (c0aa06b: no margin) crowned it after the 90 s hold; b303022's cap never
  bound. The coalition truced Atreides; its war on Fremen was blocked by its own g1060 truce until g3240. Now an
  overtake needs a lead of OVERTAKE_K 0.175 x (30000 - h) (1750 at 20k, ~260 at 28.5k); a hegemony contender of the
  leader (>= 18k, within 1750: `bkstate.heg_contender`, public numbers) is no coalition partner and gets no truce.
  Check: no `act leader` flip under the margin, no `truce` to a faction within 1750 of the leader, a clear overtake
  still flips. Open: contender wars stay open by design.

- Elimination adaptation (8d1d326; user: "we need to see how factions addapt to new reality of 3 players left
  standing"). `State.losePlayer`: the dead faction stays in `State.factions`, `get_mainBase` null, its statuses and
  Influence kept, its AI no longer ticks (REVERSING "Elimination"). `bkill` drops its finish / route readings and empties
  the leader seat at once (`bkill act gone`); the next leader comes from the existing rules (`LEAD_CONFIRM`).
  `march_member` ends on a dead base (`get_isActiveMainBase`). The council ignores a dead faction's votes (reserve sizing,
  Diplomatic Congresses `van` / `pl`). Live (needs the driver to run past the kill): `gone` then a new `act leader`, `cg`
  bumps on the survivors' campaigns, no row naming the dead faction as `tgt` / `to`; how the 3-player race plays out.
  Driver (4489bbc): 211827 stalled at g2318.68 right after Atreides (an AI seat; the slot was Harkonnen) lost. Likely the
  loser's `displayLoseOutro` `ResultScreen`, whose partial pause stops `gameTick` (REVERSING "Elimination"); the testbed
  `ai-log` patch (`rules/elim.py`) logs `elim` / `outro` rows and skips the screen, the loss itself untouched; `match.ps1`
  logs `ELIMINATED:` and plays on to the `win` row. Live: `elim` + `outro` rows, then `g` advancing and survivor rows; if
  it still stalls, dump `Game.get_pauseReason` and the window class.
- Own-base defense (user: "when my base is attacked by both factions, i kind of must at least wear them down and re
  recruit units to keep fighting"). Killplan 211827: Atreides (10-11 armies, ~595k) lost Arrakeen while its armies sat
  150-300 out: 36 of 43 main-base Defense orders were cancelled within 2 s by our `retreat-all` (two stragglers lost a local
  fight and their retreat cancelled the nine walking in; `mblock` 285 rows then kept them out). Fixed b0780fa: `retreat.py`
  `_rt_homehold` holds a fight with a priority-10 Defense (in it, or walking in within FLEE_R) at RETREAT + 0.01; row `stay
  why home`. Live: few `stop src unitMicroManagement` on a Defense, 5+ armies within 80 of the base in the first strike.
  Cease Fire on the own main base (47bfb99): NoFight makes the base unattackable and stops every army and gun in the zone
  for 90 s, ours too (REVERSING "Cease Fire"); Atreides never cast it in 211827 (the trigger only knew village
  occupations). `opsbrain/ceasefire.py` 2b casts on the base zone at life < `OPS_CFB_LIFE` 0.75 (a guess), enemy power near
  >= `RALLY_MIN_H`, forecast < `OPS_CF_HOPE`; Harkonnen Toxic Vapors got the same base case (`vapors.py` a2). Live:
  `opcast MCeaseFire why base`, then the base's life flat 90 s. Siege spending (e2cc238): in 211827 Atreides sat at cp 40 /
  cpf 0 from g840 (Manpower full, 24k Solari idle): the CP developments weigh only for the Military AI type, so it never
  unlocked the Command Post; the ~34k CHOAM Solari was vanilla's `checkCHOAMShares` (`chtx src ai`), ours 4.7k.
  `bkstate.own_base_siege` (base `isFighting` below full life, or a live campaign pass on it, `bcseen`) now holds vanilla's
  CHOAM call (`siegespend.py`, row `sphold`), our plain stake (`chbuy why defend`) and non-military building pairs
  (`esteer why defend`); the Command Post gets STAND_BONUS and its unlock is requested (`rsteer` owner `defend`, 100).
  Live: `sphold`, no `chtx src ai` in the siege, `rsteer` req 8, `bdone Main_Command`, `snap` cp above 40 with more armies;
  whether `isFighting` is true on a structure under fire (assumed); Corrino's second base unread.
  Diplomacy (1254291): Atreides sent no offer in 211827 (vanilla initiation is retired for mod factions; `aimod_fpeace`
  only knew a conceded village; the members' gate refused every leader offer; Influence 50-122 vs ~135 forced, the g1800
  ballot spent 106). Now `aimod_fpeace` offers PK_BREAK (a Normal pact, ~34 Influence) to the cheapest, farthest-finish
  besieger of the main base (`structure.siege`; force-capable Atreides: PK_FORCE after an unanswered PD_HOLD); the price is
  reserved (`brsv`, `inf_reserve` = max of three) and the trim spares the Diplomatic Congresses ballot. A member accepts
  the leader's exact pact (`peace accept why peel`) only with no siege of its own on it, another faction still at war with
  it and its finish > PEEL_ETA 80 d (a guess). Live: `pdec act truce why break` / `act force`, `dsend tc`, `peace why peel`,
  `dstat` War -> Peace, the base's loss stalling.
- Attackers under a Cease Fire on the target base (user: "cease fire should stop, so our ai must be smart enough to maybe
  pivot to a village meanwhile or retreat and regroup"). Built 8e1423c: `bkcamp/cfhold.py` (phase 2, base zone carries
  `TCeaseFire`) stands the go's clocks still (`bcgdu` = the block's end; `bcsdt` / `bcsat` refreshed, `bcsbd` / `bcsgu`
  cleared: no `kspent`, `kitend` or regroup from the block) and, while the time left exceeds the stack's walk `bcget`, sends
  the member pass to the muster (staging refill, foothold capture); then the go resumes. `opsbrain/bkjam.py`: a Smugglers
  member jams the base zone (`opcast why cfbase`). Pull-back (b829750): a protected marcher held P_RAZE, so the muster's
  P_RALLY claim was refused and it would stand on enemy ground the whole block; under `cfh` the muster renews a held
  marcher at P_RAZE (`_claim_member march=`) and walks it to staging (refill / kit / spare / stamp gates off for it),
  membership untouched (the resume only renews it); no staging structure, no hold. The Patrol replaces a direct ArmySiege
  (already cancelled under NoFight); raze / waves never run in the block (the muster ends the pass). Live: `cfhold` hold
  then resume, armies leaving the base for staging, no `bcmem` loss / release / re-admit across the block, no kspent /
  kitend; whether the stack is back in time (`bcget` is the departure walk); the jam accepted on a base zone.
  Live only: healing at home under the base's guns (every village near the ring read `heal avoid`).
- No-drain ground (user live 1bfa15c: "fremen just gathered at neutral territory for no reason"): the engine's
  `Army.isInHostileZone` drains everywhere but own / team `alliedZones`, and a Peace partner's zone only with attr 456
  (Corrino Imperial Command); neutral never. `shared._nodrain_zone` carries the truce clause and now also gates the
  foothold pack's gathering point (`muster.py`; else it gathers at staging) and the approach walk (`go.py`). `gather.py`
  holds an army only while `isInHostileZone` is false (Fremen held 12 armies on neutral ground near Ur-Al'gah at g1302:
  `dact src gather`). Built efbd6e5. Live: no `gather` row off own ground; armies still arrive together (the hold's old
  reason, a lone army vs the militia); Corrino at truce reads 456 off the faction (unverified). Left: `aimod_land` stays
  own-zones-only (a safe subset: it only over-estimates drain).
- Killplan 211827 (build 1bfa15c: late bars, chain reading, unattackable picks, foothold Annex kept, route-length supply,
  heal crossings, re-arm gate, safe rotation homes): **first base kill**. Arrakeen 40000 -> 13139 (g1540 Fremen `kstrike why
  bar`, ring 589k; waves to g1900), held g1900-2140, then `kstrike why plateau` g2165 (205k) -> 293 at g2315, dead ~g2316;
  Atreides (`humanSlot` 1) eliminated, the end screen froze game time at g2318.68 (driver: match exit 4). User: "good first
  base kill". Agents on: the driver continuing after an elimination; how well Atreides defended; the survivors' adaptation
  to a 3-player race; staging on neutral land (user: Fremen gathered on neutral ground; supply holds only on own ground,
  Corrino also on truce ground).
- Killplan 203635 (build 4c3f656: one-stack go; before cd03fbf): lost, Atreides Hegemony g3230 (h 20.4k g1200, 25.9k
  g2400, 28.0k g2700, 30.1k g3000). Base hp 100 -> 76 -> 48 (best yet): go 1 `phase` 2 g1515, `approach` `walk` 42-50 /
  `wait` 0-8, `kstrike why melt` g1570 (Fremen ring 296k), waves to g1850 (hp 76); go 2 g2135, `kstrike why bar` g2230
  (ring 558k, nm 2, hp 76 -> 48). Then nothing: go 3 g2450 (M 153k after the strike, `onring` 17k, `kabort` g2585),
  `phase` 3 -> 1 -> 0 g2730, go 4 g2835 (`nogo` low 7-12 of 7-12, Fremen `approach` n 11 g2895 but `onring` n 1 /
  104k g2935, ring 30k g3000, `kabort` g3015).
  "Fremen attack on Ulval" (user, live): no Ulval order (the g2933 `sfc` Liberate ended `space why fc`). The go's dispatch
  (`dstop removeUnit src bkcamp.build_bk_campaign` g2850) pulled Fremen's 10 armies off a vanilla foothold Annex of neutral
  Tuo-Al'mah (313 from Arrakeen) 104 s in; they waited 45 s on neutral land (`nogo low 12`), then marched on a zone route
  (hop 741,768, 61 from Ulval) ~2x the straight leg `_arrive_gate` projects; the tail went `skip refill` su 36 beside
  Ulval, vanilla Resupply sent it to Arslulah past Ulval's militia, and it died piecemeal (`retreat` stranded / doomed
  g2966-2991). Built (919b243, unrun; narrows 91ac76e, whose villages were 578-807 out): `_takeable` never takes a neutral
  village within `BC_FOOT_NEAR` 350 of the base (M / Pm skip it too); the Annex finishes and the stack marches from it.
  Check: no `dstop ... build_bk_campaign` on such an Annex, `skip why busy bo 1`, the village turns, then `approach`.
  Built (3a3191d, unrun): the arrival gate projects the zone route's length (`aimod_rlen`, travel.py) for every
  route-moved caller (`_ready_gate` / `gdep`, M / Pm / `pmx`, `gfar`, the foothold gate, the go's `walk`); a stack the route
  starves is refused at departure and a far member goes to the foothold chain. `aimod_unsafe` reads a walk past an at-war
  village with >= `RALLY_MIN_H` within `LOCAL` as overwhelming, so a starving stack's Resupply picks the clear line
  (Arn-Al'nit, not Arslulah past Ulval). Check: `approach` `walk` on bent routes, `skip why refill` at departure (not 250
  out), `heal act avoid`, no su 30-40 tail stranded beside an enemy village.
  Gap g2230-2835 (no `kwindow` in it): the wave lost ~15 armies (`rot dead`, M 697k -> 125-190k); `kspent` re-armed go 3
  g2450 with no force test (M 153k vs floor 177k, Pm 438k; 1-2 healed armies walked in alone, `kabort` g2585, 120 s
  regroup); the unscaled 1.5 / 1.65 bars then held the go until Smugglers' foothold lifted its `gfar` (Pm 886k -> 1.43M
  g2820); phase 0 g2730 on a healing dip. Built (d2e71ac, unrun; widens cd03fbf): entry / go / exit bars x sqrt(base life
  ratio), the ring bar's law (`kmk`, 1ecb7bb), one factor for all three (no band, 050843); a re-arm (`kspent` / `kitend`)
  goes again only at max(M, Pm) >= go bar and M >= `BC_GO_NEAR` x Da, else 2 -> 1 with no regroup (`p_rearm`). Check:
  `kk` / `kp` fall with hp; after `kspent` 2 -> 2 with M at the near bar or 2 -> 1, no `approach` n 1-2 then `kabort`.
  Rotated armies died at their destination: `_nearest_home` took any structure not overwhelming, so the contested Arslulah
  sietch (833,713; Atreides MissileBattery 23810 and militia beside it) was picked as often as our safe LocalSietch 10338
  (611,533), both ~340 out, and the rotation's hold kept the army there under fire (10 of ~15 dead there or on the way);
  Harkonnen's one home Zay-dak lay past MissileBattery 9684. Built (7a603ae, unrun; narrows the level-1 detour of 4b7566e /
  19805a6 for rotation only): rotation walks only to a safe structure (`_nearest_home` strict), starts none with no safe
  home, and releases an army whose home turns unsafe (`rot back why nohome`). Check: no `rot dead` at `ph` 1 / `age` > 15,
  `rot back why life` hp >= 70 then `in`, `nohome` followed by retreat / heal rows, not `hold`. Six exits dying within 30 s
  next to the base at hp 23-39 (`kl` null, melee) are not a rotation fault. The released army's walk back passed Arslulah
  (25096 died at 800,679): built in 89912eb below (`skip why crossing`).
- Killplan 201717 (build 41a6316: drain / pack commits, leader capture contest, on-ring clocks, M via refill gate;
  before the one-stack go): lost, Atreides Hegemony g3752 (h 21.7k g1200, 26.7k g2400, 29.1k g3000; `ImperialTaxPaid`
  +1000 g750 / 1500 / 2250 / 3001 / 3751). Leader g1270, `phase` 0 until g2930: P 1.27-1.92M (2.5-3.5x Da) but Pm
  0.33-0.76M under the 1.65 Da bar (190306 had the same shape). One `kstrike` (Fremen `bar` 514k g3150, base hp 99 ->
  85), `kabort` Harkonnen g3680. Raids on Atreides villages: 9 starts, ~73 `refuse` (ready / weak). Fremen reached
  27.1k. Phase 0 cause: Pm counts only power that can walk to the base; Smugglers 0.5-0.9M and Harkonnen 0.3-0.4M were
  `gfar` all game (refused at max supply: a ~740 walk costs more than max supply 155-225; no supply damages health,
  `Army_Supply_NoSupplies_MaxHealthDamageRatio`), their foothold chain Authority-bound (`footx` why 4: Harkonnen au
  39-216 vs cm 218 g1670-2610 after its one `footann` g1620; Smugglers au 72-285 vs cm 175-295, no `footann`); Fremen
  alone read Pm / Da 0.14-1.72 against the 1.65 bar held 20 s. Built (cd03fbf, unrun; widens the 2026-10-24 `urg` pair,
  1.65 / 1.5 from baseline 9c4f928): a leader at >= `BC_LATE_H` 18k Hegemony takes the 1.2 / 1.25 Da bars at any ETA
  (`phase` `late` / `kp` / `kk`, `state` `kp` / `kk`); `urg` unchanged. Check: `phase` 0 -> 1 well before g2930,
  a strike per go, base hp falls. Reopen: the 20 s hold never holds (then a smoothed Pm), muster exits after 600 s.
  Far members' Authority: income ~0.2/s, a step ~1000 s. Harkonnen was cost-bound g1670-2610 (no leak), then had au
  223-405 idle with its armies fighting at home; Smugglers completed no Annex after g1229 and put ~270 of ~380 Authority
  into six Underworld HQ installs (`uhqx` n 8 -> 14) because the HQ hold read only the denial reading, dropped on why 5.
  Built (f0e29db, unrun): the chain reading (`bcfnt` / `bcfnd`, the cheapest candidate's cost on why 4 / 5) caps the HQ
  installs; `footx` `ca` / `cp` / `nf` / `rf`. Armies side (log 203635): Smugglers' pick held Marnit g2235-3195
  (`footcap` x22, no `footann`) with `footsg` `ba` false (`canBeAttacked`) in 22 of 22 rows while the muster claimed up
  to 17 armies for it (Harkonnen's Tuo the same in 201717). Built (500d644, unrun): the candidate scan drops a village
  `canBeAttacked` refuses (not one we already besiege), `footx` `ub`. Check: no HQ install at au reaching `ca`; `ub` > 0
  then a `footcap` with `ba` true, `footgo`, `footann`; `nf` / `rf` explain `pb` if it stays under `pn`.
- Killplan 194621 (build ff6cbf0: stones vs HQ Authority, foothold raid hold, ring off sand, go foothold, wave chase):
  lost, Atreides Hegemony g3001 (h 23.3k g1200 flat to g1800, 26.8k g2100, 30.1k g3000; `p` 1960 from g1500). `phase`
  0 -> 1 at g1420 (190306: g2140). Three goes, no `kstrike`, three `kabort` with `ring` 0-120k: go 1 g1565-1870 (Fremen,
  the one member in reach, `footcap` `rch` true through the go and `footgo` g1690 / g1875, no `approach` until the
  abort; Harkonnen / Smugglers all `gfar`: `gofoot` n 11-15), go 2 g2020-2345 (ring 47k -> 535k at g2175 -> 42k at
  g2195; Harkonnen `kabort` `arr` 205k of `need` 209k), go 3 g2495-2940 (`krdv` plateau g2660 ring 317k nm 1, ring 40k
  at g2680). Skips in the goes: `refill` 228, `busy` bo 4 (Resupply) 89, bo 1 51 (Fremen go 2). Footholds:
  Harkonnen `footann` g1085 (a step; still `gfar`), Smugglers `footann` g2000 (190306: g3140) after `gofoot`. No
  `spare`, `wchase` or `kstrike` rows (no wave).
  Waiting on enemy land: go 2's 8 Smugglers armies stood at the 250 rendezvous g2145-2190 (ring 535k over the floor 171k,
  under the mass bar 752k), bled ~0.5 % supply a g and went home on Resupply (ring 42k g2195); go 3's Fremen were fought
  at 245 out by Atreides (fights 190-340 out, idle 100-250). Built (66fd0ba `m_own0`, unrun): before the strike M counts a
  claimed army only through the dispatch's refill gate (Fremen at su 26-38 % had M 1.157M vs ring 535k).
  Go as one stack (user 2026-12-17: waiting on enemy land is inefficient; players move one big stack and plow through,
  Annexing or pushing the base). Built (c75ce4e, unrun): a member forms its stack on its own ground and leaves as one at the
  planned arrival `kdue` less its own walk, marching to the ring point; members sync by departure time (`bcget` walk,
  `bcgdu` planned arrival = go time + longest walk, fixed once set; `approach` `walk` / `left` / `wait`; `onring` `p` /
  `since`); `kstrike why arrive` when due with the floor held and nothing arriving; `kabort` / plateau / timeout and the
  phase cap count from `kdue` (a march is never a wait); `gfar` members advance by the foothold Annex (`gofoot`,
  `footann`) and join late. Deleted: the rendezvous and its own-ground search (c2c2752, 89af93c), `krdv`, the coalition
  Supply Drop's wait for it, `drain` / `pack` and `_arrive_gate` `reserve` (f033980), `ksp` (66fd0ba), the dispatch
  clocks and cap shift (4300bd4). Guesses: walk speed `CONTEST_SPD` 6 u/s (engine writer not traced), `BC_KS_DECIDE_T`
  60, `BC_KS_GATHER_MAX` 120. Check: first `approach` from the longest `walk`, `wait` = longest - own, members' `onring`
  `since` within a few s and near `walk`, `kstrike why arrive` after the first `onring`, no `skip refill` / Resupply on
  go armies before the strike, base hp falls per strike. Reopen: stacks idle at the door (speed too low) or late (too
  high); `kabort` right after `kdue`; a late `gfar` member joining as single armies.
  Hegemony jumps (`hadd`): +1800 Za-iel (neutral special, Atreides Annex g2324), +1800 Qafwan (Fremen's special, taken
  g2996 while Fremen retreated), `ImperialTaxPaid` +1000 g1500 / 2250 / 3001, quest +300; Crafts ~1k total; Landsraad 0.
  Fremen's Ulval Liberate (g1713) cost Atreides 1800, the one denial. 0 raids on Atreides villages (249 `refuse`: ready
  177, armies held by goes ~1100 s with no strike); `spare` never fired (quota 2.25 Da over `Pm` outside phase 1);
  nobody contested Za-iel (Smugglers scored it 34-38). The tax cannot be cut (user; engine: `SpiceReport` pays or skips
  the contract) and no resolution touches it (`TerritoryContest` / `PortfolioScrutiny` only add Hegemony, not on the
  ballot). Built (904bc85, unrun): a level >= 1 member scores the leader's counted neutral captures (`vhu` / `vhs` 1, 3)
  x `DEN_CAP_W` 1.5 (guess) in its Annex picks, before the denial drop. Check: `acand` / `ascore` up on a village in the
  leader's `vheg` c1-c3, a member Annex on it before the leader.
  Go 1's 300 s: the entry counted Fremen's Ulval foothold siege (829k of `Pm`, `_takeable`) while the `go_raze` foothold
  hold (user rule 2026-10-25, matches 60 / 62 / 69: kept) sent those armies to the muster; the siege ended g1745 (village
  ownerless) but the g1690 pack's `BC_FF_GO_T` grace held to g1840. Built (0245d09, unrun): `_takeable` excludes a siege
  of the army's own `bcfan` village from M / Pm and the dispatch take; the hold ends when a siege seen live (`bcffsn`) is
  gone. Check: no `Pm` jump from a held member at `phase` 1 -> 2, `foothold` rows end within ~30 s of the siege, then
  `approach`. Open (live): why no `footann` after the Ulval siege (village ownerless g1745).
- Killplan 190306 (build 323a7e2: kit ETA, go cap, rendezvous on land, spare armies): lost, Atreides Hegemony g3365
  (h 24.6k g1800 -> 26.1k g2700 -> 28.2k g3000, `p` 3360). Leader named g1010, `phase` 0 -> 1 only g2140 (182854: g1255).
  Strikes: Fremen alone g2295 (`krdv` bar 629k nm 1, `wave` K 518k vs A 550k) left hp 99; Smugglers g2980 (`krdv` nm 2,
  `kstrike` melt 510k nm 1) hp 99 -> 86; Harkonnen `kabort` g2685 (ring 0, arr 47k of 140k). `kitwait` `eta` 1e9 with `sab`
  true at g2820 (el 15-19). No `spare` rows (phase 1 / 3 lasted ~25 / 120 s); phase 0 press: Smugglers / Harkonnen
  `bkpress` `ay` 0 with `as` 48-84 of `ar` 72-96 (supply budget), 2 `raid start` on Atreides, 64 `refuse` ready, 22 weak.
  Phase 0 supply refusals checked: right. Smugglers / Harkonnen `am` 0 (fail even at full supply; max supply 225-275,
  reach ~300-365, ~470 with a free drop) against Atreides villages 450-1000 from theirs; Fremen, the only neighbour, was
  refused `weak`. Budget untouched. Built (b3231ce, unrun): `bkpress` `sdm` (nearest leader village's land distance) and
  `ad` (refused armies a free Supply Drop would carry). Distant members' remedy is the `bklv` stepping stones.
  Stones: Smugglers had them (`bklv` n >= 1 in 32 of 34 rows, Damwahad 149 Authority), Harkonnen none until ~g2530 (`dm`
  568). Smugglers' block was Authority: `gfx` wait Authority; 9 Underworld HQ installs (44-86 each) passed the Annex
  reserve on their pay bypass (g1272: 150 -> 64 a second after reaching the stone's cost; g1857) or a stale reserve (g1428,
  scans paused up to 290 s). Built (c387c04, unrun; extends 3cd5420 / 8467176): while a stone is scored (map `lvst`) the
  reserve counts 300 s (`UHQ_LV_T`, guess) and no income HQ bypasses it. Check: `uhqres` pay 0 while `bklv` n > 0, an
  Annex order on a stone. The `bkden` drop (4906091: stone needs cost + foothold `need`) stays: the foothold (base
  attack) keeps first call on Authority; see the foothold agent below.
  Base kill diagnosed, no code change: phase 0 held by `Pm` < 1.65 Da (Pm 0.24-0.92M, P 1.5-1.8M; Smugglers' 460-660k
  all `gfar`, `footx` why 4 x33, `footann` only Zay-dak g2775); the g2140 entry was Smugglers' Za-iel raid counted in Pm
  (gone by g2205). Lone strikes were the full ready force (Fremen ring 518k = 93% of M; Smugglers `nogo` low 8, Harkonnen
  busy / refill / worm). Kit `eta` 1e9 = no Landsraad 2
  post (Fremen lost it g2514, Smugglers g1836, Harkonnen L2 only g2874); `kit_eta` per day is right.
  Worm flee did not dissolve the strikes: `direct` n counts walkers only (Smugglers n 12 -> 0 at g3005, 5 s before the
  first `wflee`); 207 `wflee` vs 5 `weaten` within 260 of the base, armies re-sent ~5 s after a flee. The waves lost to
  defenders: armies chased them 60-130 out (micro Attack(Army)), hp 12-50, then Resupply (`busy` bo 4); hp 99 -> 86.
  116 of 274 `wflee` / 3 of 8 `weaten` lay within 70 of the ring (590, 816), open sand with rock 19-20 away. Built
  (865d944, unrun): a ring bearing open to worms loses `BC_KS_SAND` 0.5 key (`kring` `sand`); `direct` `nf` (fighting
  near the base); `Ms` renamed `Msum` (each member's M counts partners, not a coalition total). Check: `kring` sand 0,
  flee / eaten near the ring fall, `direct` `nf`.
  Wave armies drawn off the base: Smugglers' wave (g2980) was turned by two Atreides Hawks (flying, range 35) hovering
  70-110 from Arrakeen; vanilla micro's Attack site sent ArmyFight (d31 -> 60-130 out) and `raze.py` left fighting
  armies within 400 alone; a fight state has one target, so they dealt the base nothing (99 -> 86, then Resupply). Built
  (c71eaca, unrun; extends 4f98ca9's spos fight refusal): `micro.py` `wave_chase` refuses a wave member of this go an
  ArmyFight on an army farther than `BK_ENGAGE_R` 70 (guess: stand-off 31 + Hawk range 35) from the base (row `wchase`);
  `raze.py` re-sends ArmySiege to a chasing member at the idle cadence. Not covered: the ring's armies before the commit
  (Fremen vs hero g2290). Check: `wchase`, no wave `micro` Attack(Army) beyond 70, `direct` `nf` / `n`, base hp per wave.
  Foothold lost to raids: `footx` `nc` 0 g1445-2150 was every step candidate Devastated (Run-riyah by Smugglers' own
  raids g1210 / g1910, Za-iel by Fremen g1456 and Smugglers g2147, Zay-dak by Harkonnen g1178 / g1913; ~630 s each);
  both Run-riyah `footgo`s joined the raid's Pillage siege, so no `footann`; no `footcap` g2130-2685 because the go held
  phase 2 (armies all `gfar`). The Authority drops g1245-1280 / g1410-1445 were the Underworld HQ installs (c387c04).
  Built (6053b3f, unrun): the muster stamps neutral foothold candidates (`bcffc`) and every member's `raid.py` skips
  them `FOOT_HOLD` 30 s (`raid skip` why `foot`). Check: no `raid start` on a `footcap` village, `footx` `nc` > 0,
  `footann` after `footgo`. The go kept Smugglers (8 armies at staging in `garr`, all `gfar`: `pmx` `gfar` = `po` 685k).
  Built (8b66ae2, unrun): a go member none of whose `garr` armies passes `_arrive_gate(full=True)` runs the muster's part
  (`mu_start`: foothold capture, else staging) and logs `bcamp gofoot` (`n`, 30 s); one reachable army keeps it in the go.
  Check: `gofoot` then `footcap` / `footgo` in phase 2, `gofoot` ending once an army is reachable.
- Leader runaway (182854, build 0efd095): Atreides won by Hegemony at g3337 (25.4k g1500, passive `p` 400 -> 3760 from
  Crafts g1586-2120). Kit wait the full 600 s on a preparer at 367-399 Intel (0.13/s; Harkonnen at 449-486 had no
  MDefenseSabotage `cand`); one strike g2200 (`krdv` -> `kstrike` worked, hp 99 -> 53), then 750 s with no second wave
  (`nogo` low / busy, Smugglers to Run-riyah, one `krdv` nm 1); 0 member orders on Atreides villages. Agents on each.
  Seen working: `krdv` before `kstrike`, `sdrop` casts after `krdv`, `release` nf 2, `opbuy` `kr` 500, Harkonnen's
  passive request (`rsteer` req 6, Symbols of Authority chain from g2235). Not seen: `esteer` why `passive`, `raid` `fz`.
  Kit wait: Harkonnen sat at Landsraad 0 all run (never a candidate); the 300 bar (340fe11) passed Smugglers ~800 s from
  the 500 + 500 quote. Built (5b5be0a, unrun; replaces 340fe11's `BC_KIT_INTEL` and 30c9fd9's most-Intel pick): each
  Landsraad 2 member posts `kit_eta` (s until Intel and Solari cover `getMissionCost` at net production per day, map
  `bcin`); the long wait holds only while `eta + el` <= 600, else `BC_KS_NOPREP`; preparer = least ETA; the release holds
  while `eta` > `BC_REL_ETA` 270. Check: `kitwait` `eta` falling ~1 s/s, `kittimeout` ~120 s when `eta + el` > 600.
  No second wave: `nogo` low / busy were armies still marching / on vanilla Resupply (real refill); Smugglers' `take` at
  Run-riyah pulled its armies off an Annex siege toward the ring. The re-armed go (`kspent` g2580) released at g2890 (el
  310) and the phase cap (`BC_GO_MAX + shift` 450 from the go time) regrouped it at g3030 mid ring leg; armies at the
  230-300 rendezvous lost ~0.6 % of max supply a second. Replaced by the one-stack go (c75ce4e, Killplan 194621).
  No press: the campaign held every gate-admitted army through phases 1-2 (`bkpress` `ar` 60-105, `ay` 0; `raid refuse
  ready` `n` 0 of `nr` 3-14; 1 press post). Built (9bf8d0d + ebd6142, unrun; relaxes b5bc2df's gate-refused-only): in
  phase 1 / 3 with no strike committed the muster claims only the member's share of `BC_SPARE_K` 1.5 x the go bar; the
  rest are stamped `bcsa` (`bcamp spare` `rq` `rh` `nf`) and `_launch_ready` takes them (and kit-release `bcrl` ones)
  for leader villages; never in phase 2 (the go claims all; strike mass counts); the keep `camp` drop fires once the go
  is on or a strike committed; `bkpress` `ah`. Engine: Annex / Liberate stops the village's Crafts Workshop (8/day) for
  the owner. Check: `spare` rows in phase 1 / 3 only, `ah` and `ay` > 0, orders on leader villages, `camp` drops only
  after `phase` to 2 / `strike`, go rows unchanged. Phase 0 supply refusals: checked right (Killplan 190306 above).
  Crafts-aware press. Built (764feb6, unrun): `rules/vheg.py` weight = `HEG_SPEC_W` 1.0 (special region) + `HEG_CRAFT_W`
  0.5 per working Crafts Workshop (`Structure.buildings`, `get_isWorking`); the press pick divides a leader village's
  distance by 1 + `HEG_PREF` x weight; the village-reach steer boosts stones x (1 + `HEG_STEER` 0.5 x weight); rows
  `bkpress` / `strat` / `raid start` / `bklv` `hw`. Engine: Pillage (Devastated) does not stop the workshop (only Annex /
  Liberate does; Devastated also blocks our Annex 20 days), so raid order is unchanged. Check: `hw` > 0 on the picked
  village, orders on workshop villages first.
- Foothold chain (161849): Pm stayed ~0 g850-2255 (`pmx` `gfar` = all of every member's P): a member's armies count only
  once it holds a village in walking range of the base. Fremen's pick ended on the power test for ~850 s with 4-5
  affordable candidates (only the top one was tested): built (35d0d4f, unrun) the test per candidate, `footx` `np` / `pb`
  / `pn` (`pb` < `pn`: our free power is short; else armies near the villages). Foothold siege (173548): the siege works (Zay-dak
  `footgo` g2795 -> `footann` g2865). Idle stretches: the pack gathering (~195 s), and after `footann` the pick ended on
  the power bar on a village already ours, so vanilla's Resupply took 11 armies home and the paid Annex was abandoned
  (~230 s). Built (68247e9, unrun): a village we occupy skips the power test. Pick order (49e0a5d, unrun; overturns 35d0d4f
  "every foothold first" only across the reach line): Run-riyah (610 from Arrakeen) left `gfar` = `po` 1300 s while the
  guarded Tab-Al'nun / Birnin outranked Za-iel (447); a candidate whose capture puts the base in the `_arrive_gate(full=True)`
  reach (`_foot_reach`) now ranks first, `footcap` `rch`. Tab-Al'nun / Birnin got no armies (`footsg` n 0): the zone route
  hops south around the deep desert, worm flees / resupply holds kept them off it (geometry). Check: the pick `tgt` with
  `rch` true first, `gfar` -> 0 within ~250 s of its `footann`; `rch` true then `gfar` = `po` for minutes = the reach
  formula is optimistic (drop credit, max supply). Other stalls: `footsg` `dd` / `nt` / `us` / `ba` (c3dd6be). Harkonnen's Qadwaz waited ~400 s on Authority (`footx` why 4 g940-1330): a pre-plan
  vanilla Annex (Tuoin, ordered g818, 145) was charged ~g930 after `footgo` at au 223 (cm 176); then only ~0.3/s
  income, no spend, `bkden` holding neutral Annexes (checked, no misallocation; Smugglers likewise, Fremen power-bound).
  Cancelling an unpaid neutral Annex when the denial reading comes up: ruled out, not recurring (of the 4 archives with
  `bkden`, only 161849 Harkonnen Tuoin is clear; 165117 / 173548 were charged before the first `bkden`). Engine: Authority
  is charged when the occupation starts (`implStartOccupationAction` -> `useResources`), a cancel after it refunds
  `sunkCost`. Reopened by 221611 (Status, stack reach): the reading now holds through why 5.
  The `bcgo` refill-loop check (927 rows, all `age` >= 8, 764 at hp and supply >= 90%, no re-send cycle) fits the muster
  dropping the army (capture ended, `gfar` refusing the base walk), not a loop. Check: Fremen `footcap` ~100 s after
  g850 (was g1695), `gfar` 0 soon after each `footann`, phase 0 -> 1 once Pm reaches 1.65 x Da.
- Go never struck (165117, 173548): 2f76ae6 (`kitdrop`, `kneed` floor, `kstrike why melt`) worked in 173548: kit bought,
  `kstrike` plateau g3475 / melt g3755, Arrakeen hp 99 -> 29. Then the go sat in phase 1 for 555 s (g4455-5010, M 1.4-1.8M
  vs Da 0.7M) waiting for a second kit: Defense Breaches costs 500 Intel + 500 Solari; Fremen, the preparer, earned ~0.37
  Intel/s from 39 and never passed 462; `kittimeout` did not stick (`l2` false one pass, then `kitwait` again until `urg`).
  Built (340fe11 + 1da8e5e, unrun): a main base under `BC_DMG_LIFE` 0.6 waits for no kit; the timeout is sticky per muster
  (`bckto`); `l2` needs Landsraad 2 and `BC_KIT_INTEL` 300 Intel (`bckc`, a guess from one run); `_arrive_gate` asks only
  `DR_HOLD_SUP` of an army on our land when the target is a damaged main base (Fremen's four full armies 450-480 out were
  `skip refill` 300 s). Ring geometry: overturned by 221611 (below). Check: no `kitwait` at `hp%`
  under 60; `kittimeout` never followed by `kitwait` in one muster; fewer full-supply `skip refill`.
  Ring trickle (re-arm g4035-4335): armies from 450-1000 out reached the 100 ring 1-3 at a time; Fremen's 3 stood
  alone, vanilla's fight micro sent them at the defenders (dead / fled at hp 4). Replaced by the one-stack go (c75ce4e:
  stacks leave together by walk time); check `kstrike` `ring` / `nm` far above 17-71k / 1-3 armies.
  Second kit: the preparer role fell to the first in order (Harkonnen at 200-270 Intel) while Fremen (462) bought
  100-Intel ops (Gear Sabotage, Supply Drop, Sand Cloak) as a non-preparer. Built (30c9fd9, unrun; overturns 11184dc's
  first-in-order): the preparer is the Landsraad 2 member with the most Intel (`bcin`), and while Defense Breaches is on
  offer it buys no op that leaves its Intel under the kit's quote (`opbuy` `kr`; Supply Drop, Assassination, Cell Search
  stay). Check: the preparer's `intel` climbs to 500 within the wait, `kr` ~500, no `cand` MDefenseSabotage flips.
  Pm (173548, phase 0 g1440-2860 with P 1.47-1.57M, Pm 0.3-0.76M): Harkonnen (0.3-0.38M) and Smugglers (0.42-0.5M) were
  100% `gfar` until their footholds in reach (Za-iel g3140, Zay-dak g2865-3180; Smugglers' first foothold Run-riyah, g1805,
  changed nothing): a foothold reach problem (foothold agent), not a Pm bug. Fremen alone gave 0.44-0.76M vs 1.5 x Da.
  Built (cf4be05 + c877616, unrun): a Resupply order before the go counts in Pm / `pmo` (not M, not near power) at life >=
  BC_DEP_LIFE with the max-supply projection (`mflux`: 230 of 233 Resupply armies back within 120 s, median 15 s); `pmx`
  `brk`, `mflux` 12. `bo` split: `bd` Defense / `bi` Discovery (`mflux` 13 / 14; code 10 had 204 of 210 back in 120 s but
  31 away at the end, no order kind in the rows). Pm / `pmo` count an army short of supply only now (d1b167c, `sh`).
  Check: `brk` > 0, Pm / Da above 1.5 earlier. Open (needs the rows): count Defense / Discovery if `mflux` 13 / 14 come
  back within ~120 s; heal trips stay busy (3 samples). Ring armies' `skip refill`: read `hp%` / `su%` (35d0d4f).
- Member Hegemony stalls (173548): Harkonnen sat at 21-23k g3300-5100 (`vheg` `p` 0, 2 taxes, `structs` 11 flat;
  Authority 5.6/d refilled to the 376 Annex cost only at g4400, then capped at 500 unspent; both Qadram Annex sieges
  cancelled by Defense within 35 s) while Fremen climbed to 30k on crafts (`p` 1140-1368) and captures. The route research
  request and the Annex focus were off for coalition members (`route_objective`: lead / accelerate only, e841bd8, no
  evidence). Built (d90e006, unrun): any response but `none` with the faction's own route `heg`. Check: a member's `rsteer`
  `req` bit 2, `afocus` rows, `vheg h` +800 per capture; `bcamp state Larm` and `kstrike` timing unchanged.
  Passive Hegemony: Harkonnen's `vheg` `p` stayed 0: its Crafts Workshop source is Symbols of Authority (behind Instill
  Fear, Monitoring Networks), started g4559, never done; every faction's Crafts pick sat refused at a full special village
  1000-1800 s (`bstall` r 157, first `bstart` ~3000 s after the unlock). Built (ac46f57, unrun): research owner `passive`
  (`Key('unlock','CraftsWorkshop')` from the data, RR_P_PASSIVE 40, under the route predicate) and CRAFTS_BONUS 40 in
  econ-score (`esteer` why `passive`, a guess). Check: `rsteer` `req` bit 4, `rdev` done Symbols of Authority early,
  `bstart` CraftsWorkshop soon after, `vheg` `p` > 0, no repeated r 157.
  Instill Fear (CANDIDATES C2; data: -10% Annex Authority per `InstillFear` village stack, permanent, any annexer; each
  pillage locks the village 22 days, so ~2 stacks pay at 5.6 Authority/day). Built (fd165e5, unrun): a Harkonnen with the
  development pillages its neutral Annex pick while the Authority shortfall at production is >= `FEAR_MIN_D` 24 days and
  stacks < 9 (`rules/raidfear.py`, map `fvil`); `raid start` `fz` (stack) / `fd` (days). Check: `fz` 1 then 2 ~650 s later
  on the same `ax`, the Annex cost ~10% lower per stack, then the Annex; `fz` stops under 24 days. Smugglers keep `RAID_KEEP`.
  Kit-wait hold: the muster claimed every free army (Larm 8-12 of Harkonnen's 13-19 at P_RALLY 65, g3300-5100) while the
  go sat in `kitwait` with M 1.4-1.8M over a 1.05M bar. Built (a813a3a, unrun): on the kit-only wait (bars met, > 150 s left,
  best Landsraad 2 Intel < 400) the staging muster holds only the member's Pm share of 1.2 x the go bar; the rest go to its
  own asks and are recalled (map `bcrl`) once the release ends. Check: `kitwait` `rel` / `rq`, `bcamp release` `nf` > 0,
  `Larm` back before `kstrike`, no release / recall alternation, `claimx` denials fall, ring no thinner than 173548.
  Guesses: `BC_REL_K` 1.2, `BC_REL_BACK` 150, `BC_REL_INTEL` 400.
- Leader overtaken (173548): the `LEAD_KEEP` band kept Atreides as leader after Fremen passed it (28818 vs 28598 at
  g4680, real finishes tied 17 / 17 -> 9 / 9) until g5120; members traded with Fremen (`dsend` g4440 / 4880 / 4960) and
  struck Atreides; Fremen won g5250. Trades already follow the plan target (`ST_LEADER`). Built (c0aa06b, unrun): `bkill`
  crowns the late hegemony top when it has more hegemony and a real finish no later than the sitting leader's, after
  `LEAD_CONFIRM`. Check: `bkill act leader` within ~90 s of such an overtake, `vplan lead` with it, no `dsend` to the new
  top after it, no leader rows alternating between two factions in a close race.
- Mass (1254e8b, unrun): only Fremen reached the base (7-8 of 15-18 armies inside 80); Harkonnen was at peace until
  g3320, then 1-3 free armies (vanilla Annex sieges); Smugglers 700-800 out (supply). A wave decayed 7 -> 1 in 90 s:
  a rotation release kept its wave stamp and went in alone; a late member's first arrival left alone. Now a release
  clears `bcdpa` (re-enters through the ring), a late member waits for the pack bar (`_late_member_wave`); rows `bcp`
  `n300`, `skip` `bo`. The 45 ready radius leaves out 0-3 fringe armies: not the limit. Check: no one-army `wave` `K` rows. Harkonnen's busy armies (57 of 59 rows in 134810) sat in vanilla priority-3
  Annex sieges of neutral villages 578-1259 from Arrakeen; the go's dispatch now takes such an army (`bcamp take`,
  f7323b2), never from a leader-village siege; M / Pm count such an army available (`shared._takeable`, 91ac76e).
  Check live: whether vanilla re-picks the freed army.
  151125 gap g2640-4065 (no go): the first wave died in combat (K 314k vs D 1.2M, `stranded` / `doomed`; `sup` on
  `kabort` is support power, not supply), the next go failed to regather (`kabort` g2635: ring 147k vs floor 170k),
  `kitwait` g2760-2860, Pm 1.1M -> 0.1M while armies healed, phase 0 g2880 (before the forced truce), then Fremen's 12 armies (692-807k) sat in Atreides-village sieges that Pm excluded, under the ~1.0M entry bar
  until `urg` g4035. Built (c6c27ad, unrun): Pm in phases 0-1 counts a leader-village press (`_leader_press`; M and the
  dispatch unchanged). Check: `phase 0 -> 1` near g3550-3650, `strat drop why camp` after it, no earlier `skip` /
  `wave`.
- Leader-village reach (e1cfb05 + 4906091, unrun): in 173548 the steer scored (`bklv` n 1-3 in 19 of 27 Smugglers rows, 8
  of 32 Harkonnen) but no stepping stone was annexed: no Annex order for Harkonnen g1331-4557 or Smugglers after g345, 0
  orders on Atreides villages. Vanilla's Annexation ended `Invalid` 24 x (Smugglers) / 8 x (Harkonnen) with `bkden`
  dropping 2-5 neutral candidates in the same minutes (Smugglers also 83 `untgt`), `MissingResources` Authority 25 x.
  `bkden` keeps Authority for the base foothold (`footx` `den` 1, `cm` 104-246 vs `au` 58-225 g1420-2300; Smugglers'
  in-reach foothold g3140), so stones must not take it. Built (4906091): a steer stone passes the drop only if Authority
  minus its cost still covers the reading's `need`. Check: an `order` Annex on a stone only with that surplus, `footann`
  no later than 173548, `Invalid` falling. Annexation `Invalid` is no launch we
  invalidate: `tryAction` ends `Invalid` only on an empty list / scored map, before any order or Authority reserve (173548:
  201 of 235 Smugglers / Harkonnen ends before g1400, no `bkden`; later, `Invalid` instead of `MissingResources` is the
  denial reading's intent). Built (4c539c8, unrun): row `annempty` (`n`, `has`, drop counts `bp` / `dn` / `ut` / `sx` /
  `lr` / `re` / `st` per empty pass). Check: `dn` > 0 intended; `n` > 0 with all 0 = vanilla scored <= 0; `ut` / `re` /
  `st` > 0 ours to review. Harkonnen after g1880: `w` 206-333 against the
  nearest listed stone 232-790 from Atreides' villages (Sand-fir ~447), so `bklv` n 0; Atreides' villages never bordered
  Harkonnen (`ready` refusals at sd 333-617), and Sand-fir's 333-364 Authority stood over `au` 161-361 plus the `bkden` need.
  Built (140d222, unrun): next ring `LV_RING` 2 x `w`, a step toward the village (`dm` < `r`), x `LV_W2` 1.5, kept by the
  denial drop under the same surplus rule. Check: `bklv` n > 0 with `dm` in (`w`, 2`w`], an Annex on it only with surplus,
  `r` falling. Open (live): vanilla never listed Tuo-Al'mah (neutral g2352-4360, 150 from Tab-lab) as a candidate.
  Supply Drops vs presses: evaluated, not built (173548: 11 of 15 casts `basekill` with 3-10 armies at the base, 4 `lock`
  casts on trips; the press `lock` rows ended `gone` with no need; Fremen's phase-1 reserved drop idled ~2000 s while its
  leader-village Annex / Pillage and Harkonnen's Pillage ended Success at supply 8-31; supply 0 hit only at the base with
  Intel 5-87). Reopen if a leader-village / foothold order cancels at supply ~0 while a drop idles in phase 1 with Intel
  >= 200: then buy a spare in phase 1 and lift the reserve only at `nd` >= 2.
- Leader-village Liberate (91 of 788 over 60 archives; Atreides-owned 15%, Harkonnen-owned 62%): mostly cancelled in
  Action with healthy armies (`ah` 0.92 at 120 s; median 90 s in Action vs 224 s for successes). Cancellers: `strat`
  keep `weak` (59 in Action, 42 with no owner army within 130), `drain` ~81, fight retreat 53, worm flee 21, `raid` `weak`
  41. A leader's stack answers in ~20-65 s against 180-198 s needed. Built (3c1d971, unrun): the `strat` keep skips
  `weak` for an Action siege with no at-war army within LOCAL (`act keep why keepact`); `opzone` pauses a siege order
  (phase 0, `opzr`) under Toxic Vapors / Orbital Strike and resumes it when the zone is clear (Zay-dak g1408 lost 7 of 8
  armies one by one); Cease Fire waits up to a full block in Action (`CF_WAIT_ACT` 100); `sfire` `pr%` `oc` `ml` `ct`
  `od`. 151125: Fremen liberated Ulval (g480-1070, `pr` 0 while `ml` militia stood), Arn-Al'nit and Sha-dud (27 `cfire
  wait` there, then 97%); `keepact` / `opz` never arose. Check: did `keepact` sieges complete or did an owner army arrive; `opz` pause then resume; `cfire choice wait`
  `ph` 5 (does Action fail by itself under Cease Fire?). Open: the Aldalus stall (g3485-3730, `dn` 0, ended by a Cease
  Fire cast), read from the new `sfire` rows.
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
- Trading (1c1cd79; 151125: the Influence-need goods path sent 2 and settled 2; the goal-band path trapped, fixed
  1f92484; check `goodsshort` `tneed res Solari|Plascrete|Intel`, a treaty-only `tdec own income`): `rules/trade.py` (Spice-tax need and offer, `aimod_texec` with treaty-only and
  second-give terms, incoming valuation) and `rules/tradegoods.py` (goods pass `aimod_tgood` on other owners' needs,
  adviser `proposeTrade` `aimod_treq`, `_no_start` retires vanilla's three initiation checks for mod factions). Rows `tneed
  tcand tdec tsend tsettle tpay tin tquote tlink`; `tdec` / `tsend` carry `vd`. Check: `spiceshort`, `spicenone`, new
  `goodsshort`, an agreement, a counteroffer, a `proposeTrade` request (AUTONOMOUS-DIPLOMACY §2). Engine (REVERSING): the
  contract cost is the amount paid; `getResource` has no fog of war. The goods pass takes each short need in turn (`tna`,
  no repeat inside `TR_RETRY`); `pairs.py` skips a pair while `tbusy`; `tquote` reaches the steer menu (`QuoteMenu`).
  `compareGoals` on a goal-less resource returns 0 (no fault); the Research Agreement goal path (never fired: Knowledge
  has no goals; worth 0 to +30 a day vs the 300 gift) is removed (ab3822c). Open: TR_* untuned; whether the need order (Influence, Solari, Plascrete, Intel) loses a decisive purchase.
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
- Denial reading (6c0e8e9): `bkden` rows, `footx` why 4 -> `footcap`, `au` climbing, `sdrop lock` on leader / foothold
  targets (failure: `bkden` with no `footcap` for long); `pmx` `gfar` mostly = the walk is unaffordable (footholds help),
  small = count refillable armies in Pm. Open: DEN_* untuned. Built (06c3614, unrun): the
  trip lock takes step 2's denial filter (leader village or `FOOT_ANNEX` only while `denial_need` is fresh); check no
  `sdrop lock why trip` on a neutral target during a fresh `bcden`. `sdrop` reserve / emergency key PHASE / SEEN by
  `camp_base`.
- Joint press: `jp` > 0 seen (13 of 65 `bkpress`); want two members on one leader village within ~60 s. 151125 g3330:
  Smugglers on Tab-Al'nun, Fremen on Arn-Al'nit (`jp` 0): `JOINT_PREF` applied only once an ally pressed. Built
  (06c3614, 342ff4e, unrun): `jcn` also counts allies with power posted in reach; a shared village (`jcn` > 0) ranks
  before every other by the posted coalition total (list order on a tie), the same order for every member. Check: two
  members' `strat post press` on one `tgt` within ~60 s, `bkpress` `jn` > 0. Open: posts going stale unevenly; `rw nolist` on
  live `weak` drops: `getSiegeableVillages` skips a village our own order targets, now `rw own` (6b910dc); check the
  20-289 s `weak` drops read `own` (a live `nolist` = peace / supply / recon). `refuse ready` is the generic no-ready-army
  gate, all factions (151125: 46-81 each).
- Retreat ownership: after arrival the old Flee Move must not block attacks; no stop Move after a strike ends in a
  retreat; no army alternating Flee and ArmySiege; compare strike starts (`n`) with successful `dact` ArmyFight rows;
  a lower `ring` bar on a second `kstrike` at hp < 100 (`kspent` re-arm itself is seen). `rot back` stays as is (6 of 7
  releases in 151125 were `life`, healed 23-37 -> 70-100; the one `cap` army was dying in place). Built (4f98ca9,
  unrun): M skips an emergency-held or Flee-owned wave army; check `pmx` M drops on `rot out` / worm flee.
- Leader-village captures vs the base: `raid start` there in phases 1-3 only by gate-refused armies, `strat drop why
  camp` only at a phase change (0 in 134810). Supply Drops for raids: not needed (no raid refused or lost for supply in 173548). CHOAM: humans below 10% invisible as
  buyers, CH_RIVAL_MIN / CH_BLOCK_PX untuned, no `m block` seen.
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
- Worm rides: `InvalidThumperSlots` 4 in the four 2026-12-17 logs (n 10-13, 283-373 out): the thumper point
  (the flooded cell nearest the armies) had no n own-sand cells within 30. Built (209cbc5, unrun): `_ride_slots`
  replays the engine's four queries; a refusal walks (`wplan` why `slots`). Check: no `wstall` `InvalidThumperSlots`,
  `wride` rows continue. Fremen `InsufficientSupply` `wfail` after a passed filter (125641 x3:
  the drop credit was right; the real path cost was >= 1.31-1.33 x the straight estimate): `VSUP_PATH` 1.3 -> 1.5
  (48d6c72, unrun; a margin over a lower bound), and a slot refusal stamps `wslot` so `_ride_reach` credits no ride to
  that target for `RIDE_SLOT_T` 60 s. Check: no `InsufficientSupply` `wfail` after a `raid start` / join launch; no
  ride-credited launch within 60 s of `wplan` why `slots`. Built (0fb368c, 08e6eb5 `rules/vsup.py`, unrun): `aimod_vsupc(a, leg, lift, s)`
  prices the engine's own walk (sync `PathGrid.getFullPath` from our nearest land, once per target per `VSUP_WALK_T`,
  map `vwk`; per zone the army's `getSupplyChanges` / `getSpeed`, cell swapped as the engine does); `VSUP_PATH` is the
  fallback only. Check: raid / siege launch counts do not collapse (else suspect the land start and midpoint zones). Raze of a main base walks on `Structure.get_isMainBase` (878ce78). `check-worm` (`wormtest`): three warned episodes per order
  kind, every `weaten` has `moves`; a walk-back with no `wfree` / `dact` means hook the engine's chase path (`222507`).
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

- Macro audit govlead 065454 / killplan 061533 (agent; day = g/30): taxes paid on time (5/5, 7/7). Banked Authority without
  a capture (`snap` au vs `nolaunch` Annex NotEnoughArmies / NoAvailableArmy): killplan Harkonnen d73-134 no capture (au 32
  -> 398), Fremen d60-105 au 209-434 (`nlarm` ms 12: armies in vanilla Military orders); govlead Fremen at the 500 cap
  d136-175 (Built 44); research order (Built 47). Agents on:
  Built (43) (cb3e6cf, unrun; overturns d666feb / e2cc238, which skipped vanilla's lots only in a base siege): vanilla's
  `checkCHOAMShares` 20-lots took 95k / 66.5k / 24k / 11.5k Solari (govlead Smugglers / Atreides / Harkonnen / Fremen) for
  28.6 / 25.7 / 14.8 / 7.7 %; nobody reached the 30 % line, shares pay no dividend (only the 10 / 30 / 50 % lines and
  Corrino's per-1 %), a sale returns 0.8 / 1.4 of the quote, and the lots pushed the quote to ~480 past CH_STAKE_PX 200 (our
  stake buys answered `price` 43 x). `siegespend.py` now skips the call for every AI of ours; `_stake_buy` is the one buyer.
  Check: no `chtx src ai` for our AIs, `chbuy` only for Corrino / Harkonnen / Smugglers lines or a block / route.
  Built (44) (3ca2c5b, unrun): govlead Fremen at Authority 500 g3960-5200 with 13-19 armies idle. Max supply is water
  (`Army.getMaxResStock("Supply")` adds val x owner Water balance): `snap` wat 50 -> 11.5 as armies grew 12 -> 19-23 took
  `ms` 330 -> 105, reach ~440 -> ~139 off our land; Ulval 143 / Zay-dak ~150 were over the plain cap by 1-10 (`trippick`
  `cand` 1-6, `NotEnoughArmies`) while a ready Supply Drop sat idle 1200 g (`sdrop-trip` lifted only targets beyond vanilla's
  `maxSupplyDistZones`). Now `sdrop-trip` also lifts a near order whose plain read fails; `aimod_vsupd` (drop credited)
  feeds siege-join's filters and `areach`; `trippick` logs `ms` / `cst` / `cap`. Check: `sdrop lock why trip` on a near
  Annex / Liberate, no `wfail InsufficientSupply` after it, a capture and the next hop at `ms` <= 130. Water for reach:
  ruled out as a steer (RES_SOFT already treats water < 18 as full need; the fall is army upkeep; research is the lever).
  Zay-dak `req` 2.0 vs fc 1.24 is vanilla's random draw capped at OWNED_REQ_TOP (design, kept).
  Built (45) (ab70233 + 1841d70, unrun; extends ee57401 / b9126b3): govlead Harkonnen pillaged the neutral Gdak (g840) and
  Qadlulah (g1050) at au 350-445 before Instill Fear (annexed d150 / d155): both `space Annex stuck`, so unscored, and
  `annex_afford` (scored candidates only) gave `aa` false (C2 not involved, `fz 0`). The reverse: Fremen's Fadak (403 at
  Authority 500, no army in reach) kept `aa` true and the raid skip held 606 rows against 2 starts (Harkonnen 572 vs 2).
  `annex_afford` now walks vanilla's whole Annex scan into `okc` (affordable within RAID_ANNEX_SOON, reached by an army
  passing `aimod_vsupd`, scored or stuck-blocked); an `okc` neutral is never pillaged (but the fear target / a forecast
  capture); the global skip counts only scored reachable ones. Check: `raid skip why annex` on an affordable reachable
  neutral; enemy raids start while an Annex target is out of reach.
  Built (52) (f50fa4e, unrun): Smugglers' Gdak Pillage (g1581, 13 armies) was vanilla's gauge through `tryArmyAction`, not
  the raid pass (no Illicit Methods; Devastated 20 d blocks the Annex either way). `siege.build_spacing` step 1e refuses a
  neutral `Pillage` that `capcontest.annex_now` passes (the `okc` test, now one function), `space why annex`; the leader's
  forecast captures stay. Harkonnen's Gdak / Qadlulah `stuck` (g94-830, doubled to FAIL_MAX) were out-of-reach launches
  (`trippick` d 223-361 vs sup 130-146) counted against the target; the stuck counter now counts only free armies passing
  `aimod_vsupd` (`areach` drops the unreachable per launch). Check: no neutral `Pillage` order beside `space why annex` for
  it; `space why stuck` only on reachable targets; Gdak-like villages get Annex orders once reach opens.
  Built (46) (46a8424, unrun): Atreides researched Water Sellers d41, but the Crafts Workshop scored vanilla -2 (Fremen
  13-17), first picked d101-106; its special villages were full (Sha-dud FuelCellFactory / ResearchHub / MilitaryBase /
  Marketplace by d44). Vanilla's replace path compares vanilla scores, so the route-gated +40 never freed a slot.
  CRAFTS_BONUS now applies to every faction; `econ._passive_swap` demolishes the first of PASSIVE_DEMOLISH (Marketplace,
  MaintenanceCenter: a guess standing in for a value comparison of existing buildings) at a full special village without a
  workshop when it is affordable (`cdem`, why `swap` for TRES_T). Check: `cdem` then `bstart` CraftsWorkshop within ~120 g,
  `esteer` why `passive`, no r157 repeats, `vheg` `p` > 0 from d40-60.
  Built (47) (ad383e7, unrun; drops the response gate of ac46f57 / d90e006, keeps e2cc238 `defend`): every `vplan` read
  plan none all govlead, so the `route_objective`-gated route / passive owners never posted (`rdev` pk '-': vanilla's order
  decided; Lay of the Land d136-171 / never, Local Dialect after the CHOAM chain, CP 40 with Manpower / Solari idle).
  Research owner `grow` (always, RR_P_GROW 45): Local Dialect Studies, Lay of the Land (Knowledge per village; Fremen and
  Corrino have none), Outpost Logistics (Atreides Embrace Culture); `passive` unconditional (40); new `cap` (free CP < CP_SHORT
  5): the Command Post slot (42), then the HighCommand slot (35). Ruled out: gating expansion research on a victory response
  or a share of the finish ETA. Check: `rdev` Local Dialect / Lay of the Land / Outpost Logistics in the first ~25-30 days
  with `req` bit 2 and `pk` set, then `req` 16 and 4; `snap` cp above 40 earlier; does holding vanilla ~20 days delay the
  armory (unmeasured).
  Built (48) (9220c71, unrun): Influence at the cap (govlead Harkonnen 109 d, Fremen 73 d); only 2 of 8 councils had a
  charter on the agenda (random score), and Atreides won both cheaply (70-80 own votes): the slot was missing, not the votes.
  `rules/councilinv.py` `emit_surplus_invest` (end of `councilobj._objective`): an AI with objective none / watch and
  Influence above max(`inf_reserve` + PANNEX_INF, CN_SURPLUS_KEEP 0.75 x cap) clicks the best eligible non-Governor,
  non-Judge charter it lacks to (best other score + 1, >= 50) in one pass; not while the Governor charter is banked >= 50,
  the chosen charter is already one it is eligible for, or an eligible rival (the leader included) has the votes. Test
  trimmed to breakage. Check govlead: `cnact surp` before councils, never DuneGovernor, never under 0.75 x cap; the charter
  in `cnr` and our `cnv`; `lost` after a `surp` = waste. bb600b8 (unrun): engine `Politics.getInterestLevel`: a charter
  with ONE eligible candidate offers `RCSupport(false)` and every ineligible faction votes that No at interest 3, so
  `councilinv.emit_charter_opposition` reads the best eligible rival's usable votes, or the whole field's for a sole
  candidate (Built 48 read 0). A chosen charter a richer eligible rival out-votes (`chlose`) is not 'useful as it is':
  the surplus goes to another winnable charter. `emit_skip_own_charter`: the war-chest trim keeps our candidacy on a
  non-Governor charter. Fremen has no Standing / CouncilVote (`neverAccessToRes`), so no seat and only the Governor's
  charter; Standing is not sold for Influence. Ruled out: yes ballots on nature-2 resolutions (beneficiary unread). Check:
  `surp` only against a poorer field, then `cut` / `topup`, no `lost` after it; no Fremen `surp`.
  Built (49) (75940f6 + 5fac90b, unrun): killplan Harkonnen proposed Trade Agreements (tradegoods: Solari production under
  its band, stock 1134 idle) to Smugglers d73 / Fremen d75 while Authority-bound (~120 vs Annex ~188); `TreatyUpkeep` -10 %
  Authority production per treaty on both sides, agreements never expire: `aup` 7.2 -> 4.96. `trade.auth_bound` (a fresh
  `acmin` above the Authority stock, TR_AB_FRESH 300) stops proposing (tradegoods) and accepting (trade incoming, `tin` why
  `auth`) an agreement with upkeep; `trade.upkeep_free` mirrors `DiplomacyManager.startTreaty` (attribute 1110 on either
  side, Jessica's `Treaty_BothFaction_NoUpkeep`, or 1109 on the sender) so Jessica agreements stay open; the 10 at the send
  is weighed by TR_AUTH_MIN. Check: Harkonnen `aup` flat, no `dtrt` agreement while `acand cmin` > Authority, `tin` why
  `auth`; Atreides-with-Jessica keeps offering. df90f09: the LandsraadRepresentative charter (getAtbVal 1164
  `Treaty_UpkeepCost_MRatio` / 1167 `Treaty_Cost_MRatio` = 0, `trade.atb_zero`) is upkeep-free for its holder and skips
  TR_AUTH_MIN. Ruled out: breaking an existing agreement (`breakTreaty` 50 Influence, grace 10 days, no standing loss; one
  treaty saves ~0.72 Authority / day, break-even ~70 days of being Authority-bound, longer than any Annex wait).
  Built (50) (9642e99, unrun): Fremen Kul-Al'nin (killplan 061533) order 2 held 271 s in Regroup (vanilla
  `checkRegroupOrder` waits for every member): three F_Elite staged ~130 from the target while F_Sneak 2749 walked from
  435 to 199 (no `stage` row); a partial Engage needed PART_X 2.0 x `req`. `siege-engage` now skips PART_X when every
  missing member is measured and farther than STRAG_R (ENGAGE_R + 180), so the near stack needs the plain `req`. Order 1
  (86 s, Cancel) was drafted from armies already fighting ~430 away (Flee / strike / heal pulled them: real fights).
  77daf23: `sengref` row (15 s per order) says why siege-engage keeps an order in Regroup; `siege-join`'s add loop no longer
  drafts an army that `isFighting`. Govlead 065454's 60-134 s regroups are the walk of 360-770 units (Fadak's lone straggler
  is STRAG_R's case). Open: F_Sneak 2749 covered 236 units in ~257 s with no row of ours or vanilla micro (data: no speed
  handicap; ~8 u/s elsewhere): read `sengref` `part` / `far` / `M` vs `need` next match.
  Built (53) (ec6d8bc, unrun; overturns `OWNER_F` for near armies only): Fremen's 11-army Liberate of Tuo-Al'mah (govlead
  g1070-1410) launched at `sfc` 169 (407k vs 240k) while Atreides' unseen 12-army home blob (528k, 250-330 off) read x0.5 in
  `aimod_owner_pw` (zone 1); the blob arrived g1340, 7 armies fled piecemeal. (1) `siege._owner_armies` (`acc` mode)
  counts an owner army within OWNER_REACH_R 540 in full, by position (seen / last sighting / main base); raids and hunt read
  the same floor. (2) `heal/retreat.py` `_rt_sinc`: a running Military siege in Action at an at-war village (no main base /
  sietch) with a fight near is judged by the forecast over SIEGE_INC_T 60 s with its own armies; below SIEGE_KEEP_BAR 0.75
  the fight reads 0 and latches, so the siege leaves as one (`sinc`). Check: `space why fc` or another pick beside a home
  blob; `sinc` 20-40 s before the first `uleave`, none on sieges that end `Success`. `_rt_sinc` lives in
  rules/heal/siegekeep.py (b2ed915). Atreides' Za-iel Liberate (g3874-4070, `sfc` 171: 576k vs 337k) met 506-558k unseen
  Fremen within 1000; the floor counts them only if the Fremen main base is within 540 (fog, no sighting: not guessed).
  Join already sizes to the corrected H x JOIN_TO, so the whole stack goes or the gate refuses. Check: `sinc` at a Za-iel-
  like siege g4040-4070; `sfc` refusals beside an unseen home blob.
  Built (51) (4a9121f, unrun): the audit read `rally` H / M backwards (H = hostile): Harkonnen at Qadram (govlead g4398) was
  248k vs 598k, 0.41, rightly conceded; detection at contact (g4363, `dhope`) was on time. The bug: `common._cap_rem` took its
  rate record at progress 0 (militia fight, before the Authority payment), so `rem` read 564 vs 171 real (Qadram), 5763 /
  14213 vs ~196 (killplan Aldalus, holdable at 0.88 / 0.71), and the race window held every enemy army anywhere (713k vs
  629k instead of 455k vs 404k). The record now restarts at the first progress above 0; callers rally race, hunt `late`,
  gather hold, release read the real time left. Check: `rally race` `rem` within ~15 % of the time to the `end` row, no `rem`
  > 300, Aldalus-type villages commit at 0.5-1.0. 2299d5c: the flat CAP_EST 90 prior is the action's length by kind and
  owner (`CAP_DAYS_*`, day 30 s: Annex 1.5 d neutral / 6 d owned, Pillage 0.5 / 2 d, Liberate 6 d x CAP_ATR_LIB 1.1 on an
  Atreides village; the engine exposes no duration); at progress 0 the rally race still skips, other callers get the full
  length; the race uses the prior from the first progress tick. Check: `race` `rem` ~180 / 198 / 45 right after `apay`.
- Army audit govlead 065454 / killplan 061533 (agent): 40-66 % of army-time unordered, 8-26 % own-land Patrol, 12-19
  armies at the CP cap all match; captures per army-day fall 4-6x once the neutrals are gone (Harkonnen 5.1 -> 1.6,
  Fremen 6.4 -> 1.6 govlead); one enemy village flipped per match. Built (54) (24e39f4, unrun): capture mode
  (`rules/bkcamp/capmode.py`): a level-0 member not on `deny`, with >= 4 armies free 120 s (or a capture of ours running),
  takes the at-war village V nearest our no-drain land (the consensus leader's x0.6) as the muster's attrition reference:
  footholds / steps toward V and V itself (`cpm`), one pack, Annex; the next V after each capture (map `bccv`, 600 s
  without a capture -> next). Causes read: power (fc 20-67), reach (Built 44), Authority (enemy Annex 136-333 at ~8 / day),
  and no capture code at level 0. Not built: a Supply Drop credit for the direct siege (+20 % reach, no lock path). Check:
  `bcamp act cmode` -> `footcap` / `footgo` / `footann` on V -> Annex Success -> next V; `footcap` P / H vs `sfc`; army
  losses at `footgo`. `raid skip why annex` on an affordable but unreachable
  neutral switched off all enemy raids (Fremen 606 skips vs 2 starts, Harkonnen 572 vs 2; the pillage agent's
  `annex_afford` rework); Fremen Liberate of Tuo-Al'mah beside Arrakeen g1070-1410 (`wzb` without the 12-army home blob,
  7 piecemeal `uleave`, 13 -> 5 armies, Built 53) and Atreides Za-iel g3874-4070 (mutual bleed); Harkonnen Qadram (Built 51); Fremen Kul-Al'nin regroups 86 s / 271 s (killplan
  g3158-3939, Built 50); CP developments only under base siege (Built 47). Passed: neutral Annex median 100-125 s, retreats
  only below raw 60, supply deaths ~10 % of `odead`. Low priority: Smugglers' three Aldalus tries (killplan, denial of
  the leader, Atreides ForcePeace cost 160 s of 15 armies).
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
