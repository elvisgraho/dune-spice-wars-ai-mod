# Current work

Behavior rules: [AI-POLICY.md](docs/AI-POLICY.md). Engine facts: [REVERSING.md](docs/REVERSING.md). Commands and
log rows: [TESTBED.md](docs/TESTBED.md). Done items are deleted, not annotated; git log holds the history.
Last checked against archives: `20261217-165117` (build 3acaa6c, killplan), `161849`, `151125`.

## Status

- Pinned build 26892463. A match runs only through Steam; close the game before `testbed`/`install`.
- No behavior switches (user, 2026-12-16): a change is the behavior, a live match judges it, git reverts it. Only
  `VANILLA_FACTIONS` stays as config.
- `165117` (killplan, 3acaa6c): HEALTH OK, 0 traps, win row at 10.5 real min. Atreides named g1280, won by hegemony
  g4295. Members mustered (phase 1 g1515) but the kit wait held the go ~600 s (32 `kitwait`, 9 `kittimeout`, phase 2 at
  g2135; the 161849 pass of the kit wait was premature: its muster never met the bars); six rings at (590, 957) all
  `kabort`ed, base 100 -> 88. Leader-village steer: `bklv` n 0 in 83 of 89 rows; `bkpress` `ar` > 0 with `ay` 0 for
  Harkonnen / Smugglers (launch readiness empties every reach). `bstall` r 157 > 2 per 900 s at 12 of 39 villages.
  Harkonnen 10 `wfail InsufficientSupply` (tgt null). Agents on the go stage, the leader villages and the ban.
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

1. Run the unseen batch (scenarios below): `killplan` after the agents above (`footx` / `opz` / `keepact` were not
   exercised in 151125), `pivot4` / `pivot4-b`, `choamcouncil`, `spiceshort` / `spicenone`, `assassim`, `diplocase`, `govhold`, a
   fast8 with a goal request. One match each, one at a time.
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

- Foothold chain (161849): Pm stayed ~0 g850-2255 (`pmx` `gfar` = all of every member's P): a member's armies count only
  once it holds a village in walking range of the base. Fremen's pick ended on the power test for ~850 s with 4-5
  affordable candidates (only the top one was tested): built (35d0d4f, unrun) the test per candidate, `footx` `np` / `pb`
  / `pn` (`pb` < `pn`: our free power is short; else armies near the villages). Smugglers' Za-iel siege sat idle 365 s
  (`dact` ArmySiege Success every 5 s, 10 armies 4.5-13 away, no fight, no footann): the engine ended the action inside
  every pass (REVERSING "ArmySiege ends"). Not our cadence (Birnin, Tab-Al'nun captured in ~110 s in 165117); Za-iel is
  hops 0 inside our land. Cause open: `footsg` now also logs `dd` (dead), `nt` (neutralised), `us` (under siege), `ba`
  (attackable) (c3dd6be, unrun). At a stall: `dd` true / `ba` false -> drop such villages from the pick; `nt` true with
  `bs` `-` and `us` false -> a village no one can besiege; all clear with `ni` = `n` -> log `canFightWith`. Harkonnen's Qadwaz waited ~400 s on Authority (`footx` why 4 g940-1330): a pre-plan
  vanilla Annex (Tuoin, ordered g818, 145) was charged ~g930 after `footgo` at au 223 (cm 176); then only ~0.3/s
  income, no spend, `bkden` holding neutral Annexes (checked, no misallocation; Smugglers likewise, Fremen power-bound).
  Not built: cancelling an unpaid in-flight neutral Annex once the denial reading is up (one instance; build if it
  recurs in 2+ archives: `footx` why 4 right after a neutral Annex `end` Success).
  The `bcgo` refill-loop check (927 rows, all `age` >= 8, 764 at hp and supply >= 90%, no re-send cycle) fits the muster
  dropping the army (capture ended, `gfar` refusing the base walk), not a loop. Check: Fremen `footcap` ~100 s after
  g850 (was g1695), `gfar` 0 soon after each `footann`, phase 0 -> 1 once Pm reaches 1.65 x Da.
- Go never struck (165117; 161849 alike): the 600 s kit wait was futile: Harkonnen, the only member at Landsraad 2,
  held 5 of 5 operation slots (Decoy Thumper, Supply Drop, Scavenger Team, Combat Drugs, Gear Sabotage), so the offered
  Defense Breaches could not start (engine `NoOperationSlot`, REVERSING) until g2152. All six goes `kabort`ed: the
  floor was the mass bar (0.65 sqrt(life) M = 0.7-1.0M, c4e8166 / 1ecb7bb) against rings of 356k / 429k / 165k / 0 / 0
  / 0, two of them 2.1-2.5 x `need`; the first ring (872k at g2230, waiting on 154k arrivals) melted to 356k under the
  defender's 520-740k. Built (2f76ae6, unrun): slot request 4 `opcell why kitdrop` (the kit preparer frees a slot,
  Gear Sabotage kept); the plateau / decide / timeout floor is `kneed` (0.3 x Da) again, the mass bar only the early
  commit; `kstrike why melt` (`BC_KS_MELT` 0.1 guess, map `bcsrp`). Check: `kitdrop`, then `ophold` `started`
  MDefenseSabotage within ~60 s; no `kabort` with `ring` >= `need`; `kstrike` plateau / timeout / melt, then `bcp`
  `life` falling. If thin strikes only lose armies with no damage: a floor between 0.3 Da and 0.65 M, not the mass bar.
  Pm swing (g1635-2135): P steady ~1.46M, Pm 0.58-1.44M against the 1.5 x Da bar: armies really crossing the supply
  floor as they walk and resupply, Resupply / heal trips, static `gfar`; no M bug. Built (d1b167c, unrun; overturns the
  Pm part of d5ed795): Pm / `pmo` count an army short of supply only now (passes at max supply, life >= BC_DEP_LIFE;
  `pmx` `sh`); M and the hold unchanged. Check: `pmx` `sh` > 0, `gate` = `gfar`, Pm / Da above 1.5 for 20 s once
  mustered, the go within ~60 s of `kittimeout` or a started kit. Built (e633ce6, unrun): `pmx` `busy` split
  `br` (Resupply) / `bh` (heal trip) / `bm` (vanilla siege or annex) / `bo` (other); row `mflux` (`a` / `from` / `to`
  state codes, <= 12 per member pass, `more`; codes in LOG-CONTRACT). Open (needs the rows): whether Resupply / heal-trip
  armies count in Pm: `mflux` `to` 7 / 8 back to 1-3 within ~120 s with `muster` `n` rising -> count them (life >=
  BC_DEP_LIFE, max-supply projection); away for minutes or back 400+ out -> not (ring-0 goes, 013103 / 202515). Ring armies' `skip refill`: read `hp%` / `su%` (35d0d4f).
- Mass (1254e8b, unrun): only Fremen reached the base (7-8 of 15-18 armies inside 80); Harkonnen was at peace until
  g3320, then 1-3 free armies (vanilla Annex sieges); Smugglers 700-800 out (supply). A wave decayed 7 -> 1 in 90 s:
  a rotation release kept its wave stamp and went in alone; a late member's first arrival left alone. Now a release
  clears `bcdpa` (re-enters through the ring), a late member waits for the pack bar (`_late_member_wave`); rows `bcp`
  `n300`, `skip` `bo`. The 45 ready radius leaves out 0-3 fringe armies: not the limit. Check: `n80` >= 8 in a late
  wave, no one-army `wave` `K` rows. Harkonnen's busy armies (57 of 59 rows in 134810) sat in vanilla priority-3
  Annex sieges of neutral villages 578-1259 from Arrakeen; the go's dispatch now takes such an army (`bcamp take`,
  f7323b2), never from a leader-village siege; M / Pm count such an army available (`shared._takeable`, 91ac76e).
  Check live: Harkonnen `state` `M`, `pmx` `busy`, `take` `vil` neutral only, whether vanilla re-picks the freed army.
  151125 gap g2640-4065 (no go): the first wave died in combat (K 314k vs D 1.2M, `stranded` / `doomed`; `sup` on
  `kabort` is support power, not supply), the next go failed to regather (`kabort` g2635: ring 147k vs floor 170k),
  `kitwait` g2760-2860, Pm 1.1M -> 0.1M while armies healed, phase 0 g2880 (before the forced truce), then Fremen's 12 armies (692-807k) sat in Atreides-village sieges that Pm excluded, under the ~1.0M entry bar
  until `urg` g4035. Built (c6c27ad, unrun): Pm in phases 0-1 counts a leader-village press (`_leader_press`; M and the
  dispatch unchanged). Check: `phase 0 -> 1` near g3550-3650, `strat drop why camp` after it, no earlier `skip` /
  `wave`.
- Leader-village reach (e1cfb05, unrun): in 165117 the steer of e9b052b scored nothing (`bklv` n 0 in 83 of 89 rows):
  it only re-scores vanilla's Annex list (villages within 1 + `ANNEX_ZONES` zones of our land), and the walk vanilla's
  siege supply check admits is ~1.33 x army supply (Harkonnen max supply 95-265, Smugglers 160-310) against leader
  villages 232-416 from their land; `bkpress` `ar` 24-96 with `ay` 0. Now the steer's walk W is read from our armies'
  mean max supply (`LV_R` 200 removed); `bklv` gained `w` / `nc` (neutral candidates listed) / `dm` (nearest of them to
  a leader village); `bkpress` gained `as` (refused only by the supply budget) / `am` (of those, a refill would walk it).
  Check: `nc` 0 or `dm` > `w` every row -> vanilla lists no stepping stone: remove the steer and widen reach another
  way; `n` > 0 -> a neutral annex near a leader village, then `r` < `w` and `raid` `ready` n > 0; `as` - `am` large ->
  geometry, `am` large -> refill first, `ar` - `ay` - `as` large -> life / order / campaign claims. Open (needs those
  rows): a Supply Drop kept for presses (165117: every drop went to the base campaign, `sdrop` why `basekill`).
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
- Full-village ban (769663e, 1c1e56c, e1d460e, a8fa801 unrun): a 2nd refusal of k bans (village, k) and every kind
  there (`bstc` `*`) for 900 s while `getEmptyOutpostSlots <= 0`. 165117 had two holes: the scorer read k's own entry
  first and skipped `*` once that entry had expired (87 of 92 refusals inside a running ban were such kinds; village
  894 MilitaryFactory g2014 / g2029 / g3289), and any Success removed `*` though its slot made the village full again
  (894: 4 kinds in 620 s). Now either entry running bans; Success keeps `*`. Check: `bstall` r 157 <= 2 per village
  per 900 s, none inside a running ban, none right after a `bstart` at that village; `esteer why full` for every kind.
  Open (needs a live match): the 900 s expiry lets a full village be refused once per 900 s with no capacity change
  (130 cycles over 39 villages in 165117), and each refusal can trigger vanilla's replace (REVERSING: the lowest
  building whose vanilla score is below the pick's, no margin, pick drawn from the top N, is removed and the pick
  queued). Built (fb1408f, unrun): row `rdem` (f, s, k demolished, sc%, pk pick, ps%, sl empty slots before). Read:
  gain `ps` - `sc` per row and whether `pk` gets a `bstart` at that `s` within ~300 s; most rows small gains or no
  `bstart` -> drop the expiry (ban while `getEmptyOutpostSlots <= 0`); most built upgrades -> keep it.
- Hegemony per tax interval: the tax is 1000 x 1.2 with a Research Center, plus level sources (`setProd`: villages,
  regions, buildings) moving with captures; the planner already reads the modified tax. New `hadd` row (every discrete
  `HegemonyData.addValue`, not the per-tick site); `econjoin.heg` splits passive / payments / level change. Check: `hadd`
  ImperialTaxPaid 1200 / 1000, log bytes per game minute unchanged (a caller-name miss would flood).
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
  failed with MissingResources at `pdec inf` 114 vs quote 100 (agent on it). `strategyagg` per-group feasible /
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
  camp` only at a phase change (0 in 134810). Open: Supply Drops for Harkonnen / Smugglers raids; CHOAM: humans below 10% invisible as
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

- Turret lethality (`TURRET_H` 1500, guess): no turret sample in `sfire` (`cv` 0). Needs one army sieging several 2+
  turret villages with no defenders plus a main-base siege; take TURRET_H from the excess over the 3.1 life/s baseline.
- Oppression: compare `soln` and rebel armies with a non-casting match on the same seed before raising `OPP_REBEL_DAYS`
  or adding an aftermath term (casts: 39 of 39 Success, no IsInCombat).
- Resupply deaths: compare with the 6.5-8.9% of orders before (`odead` 63 rows); mission release at a life ratio for
  faction fights (live A/B). `NEUTRAL_AT` 60 is a guess; no fight with a "neutral" raider at 60-250 seen.
- Operation reactions decided: no Sleeper
  Agent retreat bias (its zone trait is hidden from the victim) and no Probe Setup vs Fremen (`aiProhibited`, no lost
  fight seen); a launch counting a started Defense Breaches (`_kit_held`) is with the siege agent. Task board is observational.
  Other questions: [CANDIDATES.md](docs/strategy/CANDIDATES.md) (Militia / Border Defense research, force peace for a
  besieged main base, contact tension step 3, intel memory, peace gate part 2).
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
- Diplomatic Congresses: with every candidate at war with the leader, back the member leading the open ballot; do not
  abstain, no per-voter first-other fallback (6b3db14's abstain let the leader win in 151125).
- One owner per army per order stage: spos stamps its step and micro yields; the Flee Move owner ends at arrival; the
  leash owns its occupier. Do not add another writer; fix the owner.
- A captured leader village cuts its hegemony once (600 medium map, +1000 special region; a level, about 15 days of tax).
- No link between abrupt defense readings and backward phase changes; no Smuggler micro-None anomaly, unbounded map leak,
  harvester re-entry into a hot field or missing special-village reach: do not reopen without new evidence.
- Vanilla `isEnemy` is `!isAlly`, so truce partners count as enemies in vanilla Defense groups, worm tests and
  Action-phase ArmyFight (handled by `dtru`). A pillaged or liberated village is untargetable 20 days. `buyx` "buy Invalid"
  is vanilla at the CP cap. Offline tests never pin AI choices (README).
