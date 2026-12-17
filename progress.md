# Current work

Behavior rules: [AI-POLICY.md](docs/AI-POLICY.md). Engine facts: [REVERSING.md](docs/REVERSING.md). Commands and
log rows: [TESTBED.md](docs/TESTBED.md). Done items are deleted, not annotated; git log holds the history.

## Status

- No behavior switches (user, 2026-12-16). A change is the behavior, a live match judges it, git reverts it. Only
  `VANILLA_FACTIONS` stays as config.
- Match `20261217-004150` (killplan, 108 game min, build 038c84a): no exceptions; the load crash is gone. Campaign:
  Fremen, Harkonnen and Smugglers bound to Atreides' Arrakeen, phase 2 from g1225-1255; base 40000 -> 30465 hp, all of
  it in g1300-1565 (24%), none after; the whole kit lost by g1900-2010 and no second wave in the last ~4500 s (step 8
  re-arm, with the campaign agent). The report's "min 23%" is the kit's hp on `kitend` misread as the base's (being
  fixed). `dtru` 6: 3 Defense groups (each would have attacked a truce partner) and 3 worm tests. `pdec wait why plan` 5 (Harkonnen->Smugglers).
  plan consistency all 0; offer cap 0 over (max 0.48); afocus set/drop single digits; `confirm failed` 0; dlead 13
  refused. Batch 6 Discovery rows: no `noslot` and no supply-floor refusal in this seed (unjudged).
- Match `20261216-222507` (build 6137e0c): Atreides reached 49.4% CHOAM eta 0 d through vanilla buying. Worm: the
  eaten Atreides trooper (Pillage siege, Engage) fled to rock 3 times in 9 s and was back on sand each time with no
  mod row naming the mover; the Engage / Regroup march is skipped inside the flee hold. Coded (batch 5): `wfree`
  names the writer (`src` micro / regroup / engage); a walk-back with no `wfree` and no `dact` means hook the
  engine's chase / auto-attack path next.
- state.json `prefs` (restored by `testbed off`) held only testbed macros and no clean original exists: `testbed off`
  now restores empty macro slots (warning), so the user re-enters their own. Snapshot rule: `mod.clean_macros`.
- Pinned build 26892463. A match runs only through Steam; close the game before `testbed`/`install`.

## Roadmap: autonomous strategy and diplomacy

- [ ] Step 9 `forbidDeclaration` (batch 10). First run `20261217-024424` (roleplay, build 7966171, 107 game min,
  clean): Atreides->Fremen (all match) `ok`, 2 dmz war asks blocked (`rpblk`), 1 `dtru`, no war; Fremen->Atreides
  (until 2400) `inconclusive` (never bit), `expired at g 2400`, Fremen declared on Atreides at g3310 (allowed). Second run
  `20261217-041712` (build df1c106, runtime table, 92 game min, clean): `rpon` src scn x2, `rpoff` expired g2400,
  Atreides->Fremen `ok` (1 `dtru`, no war), plan consistency all 0. Adviser edits (batch 15; A live, B/C unrun): (A) `roleplay.py` table `rptab` (Faction -> entries {to, until, src scn|adv,
  off}) seeded by `aimod_rpon` (sweeps lapsed: `rpoff` expired), read by `aimod_rpban`, adviser lists through
  `aimod_rpadv(fac, ArrayDyn) -> why|null` (`scoped` / `rule` rejects; `rpon` src adv, `rpoff` removed / replaced);
  (B) goals file v2 (op `rules` = the faction's complete list with `kind`, `baseRevision`; one entry per faction and
  slot, one revision counter per faction, stale judged per slot in `goalrec` / `goalrr`; `gack` gains `op`) calls
  `rpadv`; `mod.cmd goal rules FACTION --ban VICTIM[:UNTIL]`; `rpblk` reads the table (`by` scn|adv); the scorecard
  prints one `roleplay adviser` line per adviser episode;
  (C) `steer` op `rules` (digest `rules` block, guards stale / rule / 3-change budget, scripted provider, scenario
  `roleplay_adviser` + `testbed/steer_plans/roleplay_adviser.json`, CLI `--provider scripted --plan`). An empty or
  disabled adviser publishes nothing. Live (TESTBED "Adviser rules live check"): `gack` accepted x3, rejected stale /
  rule, `rpon` src adv, `rpoff`, `rpblk` only while active; `roleplay` reads as 024424 plus `src scn`. Owner `rules/roleplay.py` (`parse_roleplay` admits the
  policy as one unit in `testbed on`; scenario key `roleplay` reaches the boot like `campaignTarget`; always-emitted
  `aimod_rpban(fac, victim|null)`, `aimod_rpon` logs `rpon` once). Report `_live_roleplay`: per banned pair
  violations (`dwar` before `until`, `dstat` Peace->War without `dwar`), blocked choices (`rpblk` by src, `dtru`),
  expiry, verdict ok / VIOLATION / inconclusive. Scenario `roleplay` (fast + Atreides banned from Fremen all match,
  Fremen from Atreides until 2400). `pairs.py` checks the ban in `war()` for every kind ahead of plan / bought /
  reserve / wake / `checkDeclareWar` (no wake record, no `pdec` row, `rpblk` src dmz / pguard / bk) and in the
  order-completion war (reason Invalid, `rpblk` src order); `rpon` at the first pdec pass. Ops: vanilla's picker never launches `CB_*` (no case in
  `tryLaunchOperation`) and picks Marauders Raid
  targets from `desiredStatus` != 0 with no War test (data has it
  `disabled`, never seen live), so `ops-block` refuses it for an actor holding any active ban (`rpblk src op`).
  Live: both lines `ok`, Fremen->Atreides `expired at g 2400`.

[STRATEGIC-PLANS.md](docs/STRATEGIC-PLANS.md) is the design (user, 2026-12-16: build it from the ground up before
minor behavior bugs). Its sequence steps are deleted from it as they ship; shipped rules move to AI-POLICY.
- [ ] Step 1 observers coded, unchecked (batch 4): `dbrk` (`DiplomacyManager.breakTreaty`; callers: UI, rpc,
  `State.setDiplomaticStatus`), `dans` act cancel (`TradeManager.cancelTrade`; rpc, agent steal), `sw`/`rw` weights on
  `dsend`/`dans`, `sa`/`ph` back on the `peace` held-siege refuse row. Live: `sw`/`rw` on every offer row, a
  `dans refuse` with no `peace` row mostly sw < rw; `sa` non-null, `ph` 4/5 on held-siege refusals.
- [ ] Step 4 gate tool (batch 6): `tools/revcompare.py OLD.log NEW.log` (TESTBED "Revision comparison"): per faction
  and total per game hour, retention / missed / losses / capture tempo / decision overlap. 222507 vs 225407: overlap
  73%; Atreides focus 64 re-sets/h with 104 `drop late` (the stale `best`, fixed in batch 5); `disc` refusals x3.5.
  Open: no `afocus done` row and no campaign rows in those logs, so their retention is a proxy.
- [ ] Step 2 exit check (rerun needed). Both `closerace` runs ended on a Harkonnen Hegemony win before any tax
  (`025138` 16 game s after the press; `042108`, grant 24000, at g514 on early captures): `resAll` / `res` ADD to the
  natural score. The second run showed the batch 15b route fix live (`vplan en 1` from g10; it read 7 in every match
  before, since `MakeEnum` never matches the game's singleton `EndReason` objects). Batch 16 retune from 48 natural
  `vheg` series (median 7100 at g1350, +3.15 per game s): L at g1350 (`lateMinutes` 6), `resAll Hegemony 19000`:
  the third run (`051502`, build c315149) still ended by Hegemony at g1500, 30 s before the tax (Harkonnen natural 9400
  at g1450, above p75; `vplan` `en` 1 and no leader on all 46 rows). Grant now 17000: the fourth run (`055108`, build
  21b97dc) passed the first tax (`vheg` `tx` 1, `td` 6 -> 1 by g1450), Harkonnen became leader at g1730 (`vplan`
  `lead`), Atreides answered `disrupt` lvl 1 naming Harkonnen the soonest finish, `en` 1 on all 70 rows, no council
  objective; Harkonnen won by Hegemony at g2251 (29500 at g2140). Open before closing step 2: TESTBED expects no
  `chbuy` rows, but 48 appear in mode `stake` (income share, not the CHOAM route): amend the expectation or confirm. Live (TESTBED "Close race, no leader"): the match lasts past g1530,
  `vheg tx 1` rows before any finish, no `chbuy` / `cnobj` / `cnact`, no leader unless the 0.7 ratio holds.
- [ ] Step 3 exit check (batch 13, unchecked): `mod log --score` adds `diplomacy cases:` (counts per case: was each
  exercised) beside `plan consistency:` (verdicts, all 0). Nine archives (202515-015705): both-sides truce 30
  clusters (22 neither could pay, 8 one sent, 0 both sent); sender-side unaffordable pact 90 (37 signed by the other
  side within 120 s); third-party treaty 50 (10 with a live third-party order, none stopped by it); war -> peace 48
  (9 with a live order, all stopped the same second). Not reachable between AIs: an answer after a leader change and a
  receiver whose confirm lacks the resources, because an AI answers inside `proposeTrade` (about 1 s) and asks at most
  the partner's stock; both need a human party (the mixed-play match). New `diplocase` (fast + Influence cap 1200,
  Fremen 0 Influence) to reach `both sent`. `024424` flagged 5 orders issued under peace and 1 war on a partner:
  all check false positives (the war's own siege logged the same second after `dtend`; a truce whose treaty had
  ended still counted as partner), fixed in scorecard (batch 14). `mod log` line `plan consistency:` counts double responses, contradictory
  declarations and stale offensive orders. 225407 / 222507: 0 double, 0 stale; 3 / 1 wars on a peace partner
  (`dtend` and `dwar` st0 Peace in the same second; judge each by its `pdec` why). Open: `bcamp` rows have no
  target faction; forgone gain is only `pdec` `lost`/`hold`. Kept peace coded (batch 7, unchecked): a peace we
  bought by force holds while the saved structure is ours (`pbk`; dmz/pguard/order war: `pdec wait why bought`), a
  pact we offered keeps stance 2 while `vtgt` names its leader (`ppt`); the line now counts offer-then-war, a war
  with no `pdec` and `unrouted war` (`dbrk` st0 War without `dwar`); broken treaties are an info line. Open: a dmz
  war on a non-leader while our plan targets the leader (225407 Smugglers->Fremen).
  Peace-partner targets coded (batch 7, unchecked): vanilla `isEnemy` is `!isAlly`, so truce partners counted as
  enemies in a Defense's group (`checkStructures` f41107: silent treason, 225407 Harkonnen->Fremen g5181), in
  addOrder's Defense worm test (f41114) and in `checkActionOrder`'s Action-phase ArmyFight (any producer).
  `army.build_defense_truce` / `build_peace_targets` drop a partner's units (`dtru` src defense|defworm|action).
  Live: `dtru` rows, `unrouted war` 0, a stalled Action order ends.
  Status row coded (batch 8, unchecked): `dstat` wraps the engine's one status writer `State.setDiplomaticStatus`
  (f@14017; one call per pair), one row per real change whoever causes it; `unrouted war` counts `dstat` st1 War
  without a same-pair `dwar` within 1 s (old logs: `dbrk`). Live: every `dwar` r 1 has one `dstat` before it.
  Plan hold coded (batch 7, unchecked): with a victory response of level >= 1, dmz / pguard / order wars on a faction
  other than the plan's leader wait (`pdec act wait why plan`, `pairs._plan_hold`); the base-kill war is unaffected.
  No ally or tribute exception: neither moves strength to the leader (REVERSING "Alliance and tribute"). Live: no non-leader war under a level >= 1 plan.
- [ ] Step 8 kill time coded, unchecked (batch 4): `VP_KILL_D` 35 is gone; `kr` = (life ratio + 0.75 per further
  main base) x 527 days (23 hp/s while hit x 11% duty, matches 141526/152618/175800, no base died) + 11 days
  assembly; a running campaign's own pace (after 10 days, maps `vkt0`/`vkl0`) can only shorten it; research reads
  `vkdy`. A whole base reads ~538 days, so fresh intervene is rejected (`rej kill`) and the response falls to
  disrupt/deny (lead's call: honest estimate kept; campaign duty is the problem). Live: `vplan` `kr` ~538 on a whole
  base, falling only on a running campaign that takes > 0.2% life per day.
- [ ] Step 6 rest coded, unchecked (batch 4): `vheg` scans the nearest neutral or enemy villages (enemy lands after
  6 days, special region aiWeight >= 20 adds 1000, `w1`-`w3`), verdict 1 per slot, next payable tax in `vhtx`; a
  score focus swaps to a counted village (`afocus drop why swap`), landing before `vhtx` first. `_hold_open` measures
  the shortfall against the last reading: `holdend` at g 2988 / 3900 on `20261216-215326` came after vanilla spent
  the saved Authority on another Annex, then a shrinking shortfall still read as a stall. Only lead/accelerate
  factions focus (the other three were disrupt/intervene). Live: `afocus` swap rows, `lt` <= `tx`, `w` 600/1600,
  `gfx done`, `holdend` only after 300 s of flat `wait` qty.
- [ ] Reserve readers coded, unchecked (batch 4; quote next batch): `aimod_pdec` holds a dmz / guard war while
  Influence - the engine's quote (`HDiplomacy.getWarDeclaringCosts`, `pairs._war_cost`; rises with truces held) <
  `cnres` (`pdec` act wait why reserve, `res` on every row); the bk war is exempt; vanilla's order war is refused the
  same way. Council pursue targets max(50, best rival charter + 1); `cnobj` `pursue/wait` (reserve 0, no click) when
  the stock doesn't pay the clicks; `rdy` = chosen charter is DuneGovernor (was score >= 50). `_pannex_ok` needs PANNEX_INF + reserve. Live: TESTBED
  "Reserve readers live check" (no `dwar` / peaceful Annex below the reserve before a council; `cnact` reaches want).
- [ ] CHOAM victory bid coded, unchecked (batch 4): route choam and own `eta` < CH_BID_D 6 days latches a bid to
  > 50% (map `chbid`, released at 9 days); lots priced above the mode's ceiling (stake 200 / route 450 / bid 1000,
  guesses) are not bought (`chbuy` why price, n 0). On `20261216-215326` Smugglers' 42.6% stalled at eta 38 d:
  91 more shares at 417 (~60k Solari vs 8.5k). Live: `chbuy` m bid then `bp1` > 5000; `LOTS ABOVE CEILING` absent.
- [ ] `opvan` target coded, unchecked: `ops-target` wraps `MissionManager.onOperationUsed` (called by
  `doUseAbilityOn` inside the launch with the engine-chosen Structure/Zone), keeps it per faction (`opvt`), and
  `opvan` logs `s`/`zs`/`zid`. Live: every Cell Search `opvan` carries `s` (the searched village).
- [ ] Step 8 migration coded, unchecked: annex foothold test, base-kill op casts (`_bk_kit_sabotage`, Administrative
  Burden / Defense Breaches, `blb` cast to Structure) and raze retreat holds (heal/retreat 24/669/872) read
  `bks.camp_base`; own-base and order-target reads keep `get_mainBase`. Live: `bcamp state` tgt/cg, `opcast` why
  basekill and `bkdr`/`bkbal` name the same base; a fallen Corrino base moves casts and holds to the new one.
- [ ] Victory estimates coded, unchecked: bkill's `bkdc`/`bkdg` read `chfin`/`cnfin` (CHOAM_DPD, CHOAM_SEEN and
  the holder-only governor countdown removed; contenders count); `vplan` adds `sr` (nearest rival's route) and
  `lim`. Live: `vplan` rl choam/gov with `sr` same, `lim` from the estimator, `gap` market|vote, lvl 0.
- [ ] Step 6 Hegemony coded, unchecked (observation only): `victory.emit_heg_finish` feeds `bkdh`/`bkd` from
  passive production, the next payable spice taxes (date `SpiceReport.getNextReportDate`, payable = Spice stock >=
  `Contracts.getOutValue`, +1000 each, 25-day cadence) and up to 3 nearest neutral captures (army `aimod_eta`, Authority
  wait, +1.5 days), bisected to 30000; a capture landing after the finish is dropped. Row `vheg` (tx td tn cn cm
  c1-c3 fin fin0 sv); old observed-rate formula is the fallback. Rate is cached production only (a fast grower may
  look slower). Live: `vheg` td reaches 0 at the 750 s tax times, `cn`/`sv` > 0 with a cheap neutral near base,
  `fin` vs `bthreat d`.
- [ ] Order-war (e841bd8) unexercised: `pairs.py` `build_order_war` replaces `AIOrders.addOrder`'s completion
  closure, so vanilla's war on a new order's peace target goes through `pdec` (why `order`); a refused one ends the
  order (`Invalid`). 0 why `order` rows in two matches. Live: with a truce partner, `pdec` why order act war then
  `dwar r 1`, or blocked with no `dwar` and no stalled siege.
- [ ] Watch: `20261216-211441` froze once at g 1560 (`[AppBase] Null access` in `hxd.WaitEvent.update` every frame:
  a null entry in `Game.sysEvent.updateList`; no mod code touches sysEvent). Two later matches ran clean: read as a
  vanilla thread race (`AppBase.threadSafe`). If it recurs, trace `hxd.WaitEvent.waitUntil` via ailog.json and
  bisect pairs/dipobs/council/offercap; no guard in `update`.
- [ ] Step 8 coded, unchecked: `_bk_target` reads the faction's own `vtgt` (no State-wide `bkl` reader left outside
  bkill/victory); `bkstate.camp_base` binds the exact base (`bcb`) and generation (`bcgn`, logged `cg`); P, M, ring
  sums, kit and wave posts count only members bound to the same base; a rebind clears only the faction's own wave
  keys; a fallen Corrino base rebinds with cg+1. Tabr (20261216-202515: go at g 1960, `kabort` at 2120, arr 96% of
  need): pre-go M counted refilling armies the ring march refuses; M now leaves them out. Still on `get_mainBase` of
  the target: annex/scoring:187, opsbrain/casting:558, heal/retreat, doctrine, dmz/peace (-> `camp_base`). Live:
  `bcamp state` tgt/cg, M < P while refilling, `kring` then `kstrike` (they are `bcamp act` values, not `e` kinds).
- [ ] Step 6 survival coded, unchecked: `opsbrain/slots.py` `_slot_arbiter` answers release (`why end`), assassination
  response (`det`, locks out other requests until a search is started/held) and campaign Supply Drop (`bkdrop`), one
  verified cancel each (`opcell`, refusal `opcfail`); victim = newest held op outside Supply Drop / Cell Search / Cease
  Fire / kit ops; Cell Search scores 145 while wanted. Row `opsurv` (mask det/started/held, attacker, pc%, slots, sol).
  Archive 20261004-2314: Harkonnen held a search 400+ s after 7 launches (~1400 Solari), no release: read `opsurv`.
- [ ] Council steering (`govlead`). Second run `20261217-031317` (build 6ac1f19, 109 game min, clean): council 1
  `trim` x3 kept every stock (`cnf pl` 0; the first run spent 1250 on vanilla's ballot); Harkonnen (`pursue rs lead`)
  bid all 1400 at council 2 and 110 at council 4 and lost both: the deniers paid 2880 and 750, about twice what
  beating it took, because each denier sizes its vote to the leader alone and ignores the other deniers'. Council 8
  (two candidates) the deniers backed Fremen (batch 12 `other` choice), Fremen took the seat 1852 to 192 and
  LossOfRights removed it at council 9 by 622 to 616. Coded (batch 15c): a `deny` ballot is sized to the margin from
  the live open ballot (votes are readable per holder as cast, `CouncilResolution.votes`; vanilla AIs cast once and
  commit): the leader's choice votes + its `getFactionVotesLeft` while uncommitted + 1, less the votes already on our
  choice (minor houses included), so the side pays it once (`cnact` `cap` / `ld` / `sd`). Live (`20261217-044048`, build
  df1c106, 101 game min, clean): the deny side beat the leader at 7 of 8 Governor ballots by 5-13 votes (council 2:
  1619 vs 1610, Smugglers 720 + Fremen 890, Atreides 0), later deniers `want` 0 as designed; council 4 the deniers
  backed Fremen into the seat (783 vs 217) and LossOfRights removed it at council 5 (315 vs 305). The first denier
  to vote pays almost all (Smugglers every council, Influence ~200 after). Open: a 5-vote margin is thin (minor
  houses or the compile factors 1104/1105 can flip it);
  deniers on different candidates size alone; `rsv` still per denier (may over-reserve); backing a second rival into the seat is legal but hands it a Governor clock, so weigh that candidate's own
  finish first. Still to run: `govhold` (Harkonnen granted the seat: hold, deny, tenure win).
- `.\mod.cmd check-worm` (scenario `wormtest`). Exit 0 confirms coverage of three warned episodes per
  order kind. Check that Resupply survives, release moves occur only in Regroup and nobody is eaten while
  held. New: a standing army is re-sent, never `wlet` (`wflee` still); `wsafe` closes each surviving episode
  (dt, n, pl); a Patrol with other armies shows `dstop` removeUnit, not a whole
  stop; every `weaten` has `moves`. `wsafe` ord0/ord1 (0 = no order). `pl` is logged only for a standing army
  (a walking army's path is not rebuilt yet when read). Was: 13 of 407 warned episodes eaten; `20261216-190930`: 0.
- `.\mod.cmd check-lardah`: still inconclusive (the pin fires but the footcap picked Sablat: Authority starts at 500
  although lardah.json says 1500, so the pin fails FF_AUTH). `"resourceCaps": {"Authority": 1500}` is built, not live.
  Rerun on a clean tree; check `snap` g 0 Authority 1500, `bcamp act pinx` rows, then `footcap` at Lardah, then `wesc`.
- Fast match, base kill. Trace `kring`, `gather`, `kstrike` (reason, ring, M and member count), `direct`,
  `in80`, `bcp` and `window`. Check pre-commit exposure, actual participation and damage retained.
  Review `hdead`, `mudead` and `capyield` separately for command conflicts.

## Open: base kill

Report damage at the end of each wave and before the next, time to reassemble and confirmed losses.
Record zero-damage waves separately. `kitend.lost` counts missing wave presence, including possible exits.
Where death or survival cannot be established, report unknowns.

- [ ] Commit gate (unverified): commit and dispatch share `bkcamp/shared._ready_gate` (ready = on the ring point,
  not busy/dying/refill/held/claimed); at 300 s the strike commits only a ring >= 0.5 x the Da bar, else `kabort` and a
  regroup (`bcsgu`). Live: `bcamp act skip` why per army, `gather` ring vs `sup`/`arr`, `kstrike` why, `kabort`;
  `wave` hp%/since (damage left when the next wave arrives), `direct` age/ns/nw (time to contact, survivors). Check the
  45-unit ready radius is not too strict.
- [ ] Check the wave hold against losses and time on the base. `retreat.adj` is sampled before the hold.
  Trace a member between `kring` and `kstrike` and through its exit. A retreat can save a useful army.
  Check whether it was premature, necessary or caused by a conflicting command before adding a hold.
- [ ] Rotation owns the army until release: vanilla `unitMicroManagement` used to send ArmyFight/ArmySiege after our
  4 s hold; now `micro._our_hold` skips all three sites while `rotate.held`, and the exit walks to our nearest safe
  structure (`strand._nearest_home`, `ROT_HOME_R` 40, `ROT_CAP` 150 a guess). Live: `rot` hold/out/back/in/end/dead
  with `hp0` (survival, `hp - hp0` regained, return at >= 70%); no `dact` row without `src` on a rotating army before
  `back`; a worm flee still gets its Move. Repeat across seeds before deciding whether rotation helps.
- [ ] Order loops (batch 16, unchecked): rally.py picked a structure `heal-dead` had marked (`hbad`) as its gather
  point, so Fremen Patrols to a LocalSietch cancelled in Waiting 56 times in 38 s (`040020`); the rally now skips a
  marked structure until the mark ends. disc.py `_slot_test` read a null `findPositions` (fewer slots than armies,
  vanilla cancels with InvalidMoveSlots) as pass, so a CrashedHarvester Discovery was launched and cancelled 24 times
  (`041712`; vanilla alone does the same, 133 at a Black Market in `033510`); null now refuses (`disc noslot`). Live:
  no `waiting_cancel` warning for these; `disc noslot` rows. Open: vanilla's cause of Sietch Move orders dying in
  Waiting (REVERSING), which `hbad` only routes around.
- [ ] Order loops in fast8 `20261217-053641` (build c315149). (1) Fremen Patrol to Tabr cancelled x49 at ph 1: rally
  took an army off vanilla's Investigate (`dstop src rally ot 7`), vanilla's re-issued Investigate (prio 4) removed
  it from the Patrol 0.16 s later, every 2.5-3 s; not `hbad`, not an engine refusal. Fix (unchecked): rally skips
  armies on an Investigate order (AIOrderType 7, `INVESTIGATE_T`; enum order verified from the hxbit schema). Live:
  no rally `dstop` `ot 7`, no Patrol-to-Tabr ph 1 Cancel n 0. Open: rally `dstop` on Patrol (x65) / Resupply (x37).
  (2) Smugglers SendAssassin x745 at Aswmur in 6 game min: vanilla `Spying.checkAssassins` re-issues every tick (no
  cooldown, no diplomacy test); the target's owner Fremen was at peace, our `order-war` refused the war, the order
  ended in Cancel and came back 0.04 s later (all-vanilla `033510`: 6 orders, no loop). The refusal is right; the
  producer must read it: `build_assassin_gate` (pairs.py, unchecked) wraps checkAssassins' addOrder site and skips the
  order when order-war's decision (now shared as `_war_ask` / `_order_row`) refuses at a peace partner's village,
  logging `pdec blocked why assassin`. Live: Smugglers SendAssassin at a peace partner ~0, `pdec why order` rows
  unchanged. Open: `buyUnit("Assassin")` still runs each tick at peace (has no target at its site).
- [ ] Campaign muster that cannot reach the go holds its armies: killplan `20261217-050843` (build c315149, clean,
  118 game min; the batch 16 lever works: `kd` 2-3, intervene lvl 2 from g1740 until `elr` 1 at g2960). All three
  members mustered on Arrakeen ~1200 s with no go: the bar `M >= 1.5 x Da` (phase.py p1, `BC_KILL`) was 0.84-1.3M,
  the best M 848k (0.72 of it), base hp 99%. P (1.25-1.7M) kept the muster alive (exit `P < 1.3 x Da`,
  `BC_POT_OUT`) though only ~0.55 of P is ever counted in M (Harkonnen has no staging; refilling, `gather`, busy
  armies). `040020` reached `kring` only because Da fell to 459k with `urg` (bar 573k vs M 601k). Not a gate bug
  (`_arrive_gate` / `_drop_credit` pass armies; M sums the coalition). Next: a reachable-power sum `Pm` (numbers.py:
  members' stagings + armies within `BC_MUSTER_R`) for the p0 entry and p1c exit bars, and own `Mo` / `Po` on the
  `state` row. The batch 15 match also showed neutral retreat live (27 rows), 5 Supply Drop casts, 49 `odead`.
- [ ] Campaign Supply Drop credit (batch 14, unchecked): the drop casts on the base zone once 3 non-mech armies stand
  within 250 of the base (it did cast in 004150 / 013103 / 022227; `BC_SD_LOW` was dead and is gone), but the march
  never knew of it. `shared._drop_credit` reads `sdcamp` (written by `sdrop` while a ready drop is reserved for the
  live campaign) or `sdz` on the base zone: the projection then ends 60 from the base and the pre-dispatch floor falls
  to 0.15. Live (killplan): `sdrop see basekill` n >= 3 then `cast basekill`; far stagings in `muster` / `approach`
  when a drop is held. Open: a 90 s drop vs a spread column, the zone radius (`BC_DROP_IN` 60), the `bkdrop` slot row.
- [ ] Kit ops: Defense Sabotage on the base zone under the Breaches arrival condition. Live: `opcast` / `opfail` MGearSabotage why basekill; the zone target is unverified.
- [ ] Research requests (`rules/research.py`, coded, unchecked): `post_research_request` / `withdraw_research_request`
  (typed effect or slot key, owner, priority, deadline), resolved on the faction's effective tree (vanilla reads the
  original row's `requires`); the campaign (level 2, deadline from the real `bkd`) is the first owner. Live: first
  `rsteer` at level 2 `why pick, pick SupportStructures, req 1`; Atreides `tree`; chain researched after the pick; no
  research stall during `gfx st wait` (research reads no Authority). Next owner: an opportunity request.
- [ ] Deny counters coded, unchecked (batch 6): CHOAM leader limited by money -> `disrupt` (fb none); pool / cd ->
  `deny gap pool|cd`; gov `gap -` once `cnobj deny`; `cnobj dilute` (own share < CN_DIL_OWN 0.25, own route not
  choam) votes `CHOAMDilution` yes (every player loses 20% of its own shares, REVERSING). Needs a match with a CHOAM
  or Governor leader (none in three matches): scenarios `choamlead` (Smugglers 42% shares, 3000 Solari: others
  `disrupt lim money`) and `choamlead-cd` (40%, 25000 Solari: `deny gap cd|pool`, no war); both drop the L macro's
  Hegemony grant and allow the Economy victory (batch 10: CHOAM the only live route; a buy past 50% ends the match at
  once, expected tens of days after g900, and after the first share generation in `-cd`; `mod match` should exit 4,
  game time frozen). Live: Smugglers `vplan plan lead rl choam`, `chbuy` route then bid; others as above; optional
  `cnobj dilute` + CHOAMDilution votes (random agenda). A Governor leader can't occur while the testbed blocks the Political victory (`cnest lim off`):
  scenario key `allowVictories` (boot patch `allow-victory-*` on the console closure's blocked list) and `govlead`
  (Political allowed, Influence cap 1200, Harkonnen Standing 450 + `charter CouncilSpeaker Harkonnen`). First run
  `010514` (build 038c84a, 114 game min, clean): allowVictories works (`cnest lim inel`, was `off`), Influence 1200
  reached, Harkonnen eligible (`cnest el 1 lim charter`) g300 until Atreides won CouncilSpeaker at council 7. The
  route never ran: pursuit needed a `lead`/`accelerate` response, which needs a leader, and an eligible candidate
  ~40 days out is never `late` in bkill. Batch 9 (council pursues on an own gov route without a leader; bkill counts
  an eligible candidate within ETA_Q as late) works live: see Council steering.
- [ ] Trade funding coded, unchecked (batch 5): dipobs `_leader_gate` refuses sending / accepting a deal that gives
  the leader our response targets its route's resource (heg Spice + Influence, gov Influence, choam Solari), except
  against our own Spice tax shortage. Evidence: the leader was party to 23/37 and 12/30 accepted deals, almost all with
  a faction targeting it. Live: TESTBED "Trade funding check" (`dlead`, `leader funding:`; watch refused-send retries).
- [ ] Campaign go: arrival-based ring commit, out-of-war members kept home, no `kstrike` in the regen window (004150:
  one 140 s strike, 24% of the base). Re-arm in place (batch 8) and killplan kill days / 200: `013103` (8119620)
  held level 2 g860-2230 as designed (then the leader reached its blocked finish), the go cycled 1->2->3 three times
  and re-armed 2->2 at g2165, but the base only fell to 91% (1, 0, 8 pp per window; `skip busy` 157, `refill` 148,
  gather `arr` med 401038 vs `need` 181358, 1 `kstrike`, 2 `kabort`). Cause: the go started on mustered power M
  the muster could not take (ring/M at best 0.27; 304 of 370 `skip` rows busy or refill: armies in the 0.5-0.9
  band counted in M but unclaimed, so vanilla sent them on Resupply trips 400-900 out). Batch 10 (unchecked):
  before the go M counts only armies the muster would take (`free`, or already the campaign's and rallying).
  The muster now claims at the campaign's own refill floors (`bkfree` in behave.py: life 0.6, supply 0.5), so an
  army it counts on stays out of vanilla's 0.9 Resupply trip (heal/picks already holds claimed armies); below the
  floor vanilla heals it. Live: first `gather` ring+arr >= 0.5 x M, fewer `skip busy`, no ring-0 `kabort`, no `heal
  act detour` for 0.6-0.9 armies of a member in phase 1-2; muster time lengthens. Batch 11 (unchecked): the go's
  decide / plateau / gather-max clock runs from the base's latest member dispatch (`bcapt`), not the go time, so a
  late member (Fremen's 175 s foothold wait) is no longer counted out; ring, arrivals and `kabort` stay base-wide.
  Live: no `kabort` within 150 s of an `approach`. Killplan `20261217-022227` (build 7966171): no strike, base 100 ->
  98%: the go (g2015) dispatched 14 / 10 / 5 armies, then 80 `skip why refill` at 230-390 from the base pulled them
  out mid-approach (mustered at supply 0.5, they fell under it crossing enemy land); ring 212k >= need 192k once at
  g2105 (75 s after dispatch, no strike), ring 0 and `kabort` at g2185; no second go in 4000 s (plan mostly
  `disrupt`). The g2105 wait was right (ring 212k under the 0.6 x Da commit bar 383k; ring + arr 600k was coming).
  Coded (batch 14): `shared._arrive_gate` projects arrival supply (supply - 0.35 x the off-land leg to the ring);
  before dispatch an army must arrive with 0.5 of max, once marching only an arrival under 0.15 (the raze's starving
  floor) or life under 0.6 pulls it; M, the muster claim and the raze pre-wave read the same gate. Live: `skip
  refill` near 0 after dispatch, first `gather` ring + `arr` >= 0.5 x M, a `kstrike` within 150 s of dispatch; far
  stagings (Smugglers 600+ off-land) count only with a held drop (Supply Drop credit item). Open: one wave can't
  kill 40000 hp at 12-24 hp/s.
- [ ] Not built from the kill plan: the switching rule's "kill close" test, and
  the anvil (Plan B: strike when the defender's army `Da` stays under half its median for 60 s; `window` rows are the
  shadow).
- [ ] Siege order trace (`arm` rows, `uleave`): 33 real `removeUnit` leaves in `20261216-102437` remain to read.

## Open: commands and ownership

- [ ] Check a live retreat followed by combat away from the destination. After arrival the old Flee Move
  should no longer block attacks, even within 30 s of the original command.
- [ ] Next live match, compare strike starts (`n`) against successful `dact` ArmyFight rows. Check that a
  refused retry releases the march and that a strike ending during a retreat or emergency exit sends no stop Move.
- [ ] Memory: two batch-11 matches grew working set 2.1 -> 5.8 / 6.0 GB (private 3.7 -> 7.3 / 7.6 GB) over 118 / 107
  game min, +1860 / +2180 MB per game hour, still rising at the end; govlead `031317` +2003. Baseline `vanilla4`
  (`033510`, all four factions vanilla, 116 game min, clean): +2456 MB per game hour (ws 2.1 -> 6.9 GB), so our AI's
  decisions are not the source. Every match grew ~180-240 MB per real minute over its 20.7 real minutes, linear in
  real time, not game time. Our maps are bounded (`sweep keys` ~5.8k over 587 maps at g7080; vanilla4 runs no tick
  chain) and `aimod_log` keeps nothing (vanilla's `lib.Log.history` is capped at 200 and we bypass it). Next:
  `vanilla4quiet` (switch `LOG_OFF`), then `vanilla4` with `noRender3d` false (every testbed scenario skips the
  scene sync, which may strand scene objects), then an unmodded game. Memory per match: match.ps1 samples D4X.exe WorkingSet64 / PrivateMemorySize64 about once
  a real minute into `game.memory.json`; `mod log` copies it into the archive meta (`memory`) and prints `memory: ws
  start/peak/last ..., growth MB per game hour`. Why: `013103` grew ~3.0 -> 5.4 GB between 5 and 20 real minutes.
  Compare the line across builds: growth that rises on a build adding log hooks points at a leak.

- [ ] Move + ArmyFight within 0.5 s: 526 pairs in `20261216-190930`, 437 vanilla micro/micro (two fights steering one
  army; Harkonnen #9767 x18). Only a Flee Move made the Attack site yield; now the Reposition site stamps `rpt` and
  `_attack_resend` skips for `REPOS_OWN_T` 2 s (site inferred from 0.5 s repeats, `dact` has no site tag). Live:
  `command_conflict` micro/micro near 0; no army left without a fight for long after repositioning. Left: spos re-send
  every `SPOS_T` 4 s equals `OUR_HOLD_T`, so micro's ArmyFight slips in at each re-send (~20 pairs); strike's own
  Move + ArmyFight (14). Killplan `004150` (batch 10, unchecked): micro Attack vs micro Flee every 6 s (the 4 s `fmt`
  window expired while the army walked to the flee point, the Flee site is silent then) and strike's ArmyFight every
  2 s against a Flee Move. One owner test now: `micro.flee_owned` (accepted Flee Move, point not reached within
  `FLEE_ARRIVE_R` 20, at most `FLEE_OWN_MAX` 30 s) makes `_attack_resend` yield, and strike neither starts, joins nor
  re-sends on a fleeing army. `capture_overlap` x24 was 22 `capconflict` rows logged right after the `capyield` that
  resolved them (logfeedback skips Patrol/Discovery rows when `capyield` exists); 2 vanilla Military fights stay.
  Live: no Fremen `command_conflict` with `strike.build_strike`; micro/micro pairs only state transitions.
- [ ] Command conflicts: a strike now ends when its order reaches Action (the capture leash owns occupiers; was 14 strike->spos pairs in 152618).
  Open, no harm shown: `_do_on` stamp needs an Attack-site-only hold map (`ourmv` would block Flee); militia target
  switching; distant melee targets. Tool: `tools\ownership_report.py LOG`.
- [ ] `_take_army` (commands.py, the one owner of an army leaving an order: removeUnit minus the cancel; the last army
  stops the order). Live: whole.rally 0, rally rows >= half of baseline and n moved up, Regroup orders that lost an
  army still reach Engage (no stalled order, no trap rows). Vanilla addOrder steals from Defense / Resupply / Patrol still cancel them.
- [ ] Rally timeout (2026-12-16): the give-up clock is per D neighbourhood (a D > LOCAL from the running one starts its own).
  Live: no giveup/commit(time) within 55 s of a D's first rally row (was 20 of 113); watch rally runs > 180 s (far-D
  flicker). Near-even concessions left: 1 of ~10 lost the village in 152618; `aimod_defend`'s dhl also gates at 1.0.
- [ ] Mission ownership tie: a match where a vanilla Defense or Patrol pick ties an owned member (`claimx` held == ask),
  to see the tie kept. Campaign members stay listed in vanilla Smugglers Patrols (`capconflict`); the Patrols never
  commanded them.
- [ ] Recheck pressure in a matched run. Follow faction, target and action from selection through order,
  arrival, completion and retention. Split the old early drops into no order and actual cancellation.
  `_press_force` now counts committed members and eligible spares. Compare unique IDs with arrivals.
  Read `rw` for raid and trace Annex separately. Watch missed home defense and force lost per gain.

## Open: other behavior

- [ ] `pdec` wait audit (`004150`..`024424`; rows are one per pair per 60 s of hold, not decisions): the rise is the
  intended holds (council `reserve` 83 rows in 015705, PeaceGracePeriod / MissingResources wakes, offer hold), except
  19 / 8 rows (022227 / 024424) where dmz / pguard proposed war on a stance-2 partner the decision always drops
  (`_bk_partner` narrower than `aimod_pstance`); batch 15: the producers read the stance (`dmz._stance_partner`).
  Live: `pdec` wait why none st 2 with only war bits in `live` ~0. A war refused r 74 UnitsInEnemyTerritory now waits
  on the engine's own test (any army of ours in a zone the victim owns, `pairs._armies_hold`, map `pa0`, `pdec` wait
  why `armies`) instead of the 60 s `PD_OTHER` retry (batch 16, unchecked); live: no repeated r 74 `blocked` while an
  army sits there. `reserve`
  can starve a dmz war for tens of minutes when council spending drains Influence (watch live). `buyx` "buy Invalid"
  is vanilla `buyUnit` refusing at the CP cap (one row per faction per 30 s), not a defect.
- [ ] Liberates win 28 of 198 resolved (8 matches `222507`..`024424`; Pillage 228/330, Annex 349/449). Waiting
  InsufficientSupply (49 siege-kind `wfail`, ~6 a match) came from raid skipping `aimod_vsupc` while a free drop was
  held, and from a ride assumed after a refused ride (`wfree` stayed fresh up to 10 s); both fixed (batch 15:
  world.py `build_raidsup`, ride.py). Live: siege-kind `wfail` InsufficientSupply near 0 (a leftover has a `wstall`
  InvalidThumperSlots before it); any other Waiting cancel has a `tcan` row. The 86 Action cancels (ph 4-5) are strat
  press drop `weak`/`slow` 24, Cease Fire 23, fight retreat 21 (`unitMicroManagement`; vanilla's too: 3 of 4 in
  vanilla-only `033510`), `drain` 8, owner's Peace 8, ops 2; no order of ours replaced a Liberating army's order, and
  each class but Cease Fire judges a battle already lost (force at the drop 30-60% of `sact` M; owners' reachable
  armies `fta` 100-650k on top of militia). Liberate is simply what the AIs pick against enemy villages (enemy-village
  success: Annex 8/32, Pillage 15/42). Cause: gate 1d already counts the owner's armies over walk + action (280 s),
  but siege-join sized the order over `JOIN_FC_T` 90 s (~66% of that side), so the force at contact was a median 58%
  of the gate's `ours` and below its `theirs` in 24 of 34 failed Liberates. Batch 16 (unchecked): `siege_window`
  (siege.py) is shared by gate 1d and the join for owned villages (map `sfw`, `join` field `win`). Live: owned-village
  `join` `win` 280 (Pillage 160), `sact` M >= the gate's `theirs` in most launches, Liberate success above 28/198. Vanilla's cost
  (`AIOrders.estimateSupplyCost`, a coroutine) is zone- and wind-based, so `VSUP_PATH` 1.3 stays an estimate.
- [ ] Construction (econ.py): a building refused with VillageUpgradesLimitReached (157) twice at the same village
  capacity state is scored NaN there (`esteer` why `full`) until buildings or slots change. The ban is per (village,
  kind) in StringMaps `bstc`/`bstg`/`bstgt`; the per-village version cost 4098 rows in `20261216-190930`. The timed
  `BSTALL_*` ban stays for other refusals. Live: `bstall` r=157 at most ~1 per (village, kind, capacity state); no
  village loses two buildings to the replace path while one is pending; no village idle with free slots.
- [ ] Known refusals: war asks (dmz, pguard, bkill stage 2) go through `DiplomacyManager.checkDeclareWar` first; zone
  casts need the caster's own `Zone.isDiscovered`. Live: `dmz`/`pguard`/`bkill` war rows with no PeaceGracePeriod or
  MissingResources; `opfail` ZoneNotDiscovered 0; MGearSabotage still casts once the zone is seen; a war that never
  fires after grace ends would mean EReason Success is not index 1.
- [ ] Turret lethality (`TURRET_H` 1500, a guess): `20261216-190930` (587 `sfire` rows) has one turreted target with
  clean data (Smugglers at Birnin, one MissileBattery, 130 s): 6.3 life/s against a ~5/s cv-0 baseline, too thin to
  reprice (Adron's 24 per 1k cv was a main base). Needs a match where one army sieges several 2+ turret villages with
  no defenders, plus a main-base siege (`mb` true); take TURRET_H from the excess over the cv-0 baseline in
  `mod log --score` 'siege fire'. No reinforcement of a running siege; raid relief underestimated.
- [ ] Oppression (`oppress.py`): `opscore` casts on the best-net village when net > 0. Net = P x 0.2 + Feyd bonus -
  Manpower cost x 4 x mv, mv = 1 - stock/`getMaxResStock`, Cron refunds 2 per empty slot. Office of Order and
  `InCombat` villages are skipped; nothing pays: no rescoring for 30 s (`oppnone`). `20261216-190930`: 68 Success, 12
  IsInCombat; 94 rebel armies (6 in a no-cast match), no village lost; `soln` +177 in burst, -104 in aftermath, so the
  aftermath may cost more than the model's -20%. Live: IsInCombat near 0 (the `InCombat` trait skip is a guess);
  `opick` `cr`/`fy` (do the councillor attributes read true; `bn` was always 0); compare `soln` and rebel armies with a
  non-casting match on the same seed before raising `OPP_REBEL_DAYS` or adding an aftermath term.
- [ ] Resupply deaths (11 archives `20261216-202515`..`20261217-024424`): 437 of 853 `odead` on `Resupply(1,1)`, 6.5-8.9%
  of Resupply orders per faction end in a death. Path / cover is not the cause: deaths come ~11 s after the order at
  0.1-0.2 of the leg, the killer ~12-48 from the order start (`kl` known 68-100%, no `killedBy` hook needed;
  Harkonnen's known killers 48 of 74 neutral, Fremen's mostly turrets / Arrakeen). The armies reach vanilla's
  `checkUnits` / fight-retreat Resupply at ~5% of their mission-start hp (median 375 -> 20), mostly from a Military
  mission. Against neutrals vanilla's balance reads 1.0 (no enemy faction), so `retreat.py` took `nopow`, where any
  Military order or Defense hold ended the pass, and vanilla's melee Flee needs life < 0.3 plus a supporter. Batch 15:
  in `nopow`, ours <= `RETREAT` x the power of fighting neutral armies within `FLEE_R` -> balance 0 whatever the
  order (`retreat` act `neutral`, `en` / `my`); `odead` `lr%` = the army's last sampled life (map `alr`). Live: `en`
  > 0 at all (are neutral armies in `State.armies`? if not, the fix is inert), `odead` `lr` on Resupply deaths,
  Resupply deaths vs 6.5-8.9% of Resupply orders, no Defense re-order loops. Open: a mission release at a life ratio
  for faction fights (live A/B).
- [ ] Neutral raiders (O-waz: a Liberate dropped `weak` on `hn` 230k of renegades 110 away, not targeting us):
  `aimod_neutral` now counts a raider bound for another faction only within `NEUTRAL_AT` 60 (a guess from
  `Siege_Occupation_Distance` 20 + radii), not `LOCAL` 250 (`canAutoFightWith` needs `isHostileWith`, REVERSING).
  Affects strat, raid, release, join, hunt, defend. Live: `strat` drop `hn` > 0 only for raiders at the village; no
  fight with a "neutral" raider we sat next to at 60-250 (else raise `NEUTRAL_AT`).
- [ ] Operation zones (rules/opzone.py, row `opz`, AI-POLICY "Operation zones"): an army under Toxic Vapors or an
  Orbital Strike leaves for the nearest op-free zone unless its capture completes first. Rotation and opzone share
  one emergency hold (`common._emerg_set`/`_emerg_held`, maps `emu`/`emb`), read by micro, `aimod_striking` and every
  claim/pick through `_claimed`. Live (needs a vapors cast on an AI army; no AI casts Orbital Strike): `opz` left ~90
  after a cast (Application duration in seconds, assumed), rpm vs data (vapors ~60%/min), `go` followed by higher hp
  and no return (ping-pong = repeated `go`); `rot` rows unchanged. Forced by `.\mod.cmd check-opzone` (scenario
  `opzone`, lever `opTest` in rules/optest.py applies TToxicVapors to an AI army's zone every 30 s, row `optest`);
  exit 0 = every cast `ok` 1 with an `opz` row. Unverified: the Ability id = sheet row index, null caster accepted.
- [ ] Toxic Vapors (Harkonnen, `rules/opsbrain/vapors.py`, bought last in WANTS, needs ISpaceGuild 2, 500 Intel +
  500 Solari): cast on our besieged village, or on a Military order's target zone 90-150 s before arrival, when life
  removed from standing non-mech enemy armies >= `VAP_MIN_L` 60000 and >= `VAP_FRIEND_K` 3 x ours/allied/neutral
  there (`VAP_*` guesses). Live: `opcast` MToxicVapors with `L`/`Lo`/`n`, then `opz` rows (enemy AIs leave by our own
  opzone rule, so the effect may be a lifted siege rather than kills); `opfail` reasons; is it ever held (`ophold`).
  casting.py is at 1299 of 1300 lines.
- [ ] Cease Fire (Atreides, zone trait `TCeaseFire` 90 s): vanilla cancelled all 7 rival sieges it hit (5 logs) and
  the planner re-targeted within 1 s. `rules/cfire.py` wraps the closure's can't-attack cancel (site 6; it hooked site 4, a Success call, until batch 16, so it never acted) and keeps the
  order when the block ends within `CF_WAIT_T` 40 s. Live: `cfire` choice wait/drop with `left`; a `wait` order
  survives the block and its gauge keeps progress (assumed); if it ends `Fail` in Action, set `CF_WAIT_T` 0.
- [ ] Operation reactions (unbuilt): retreat bias vs Sleeper Agent
  (OPS_SLEEPER_K 0.1), Probe Setup vs Fremen, a launch that waits for an op about to finish. Verify base-kill op
  timing and loadout purchase failures first.
- [ ] Task board is observational. Earlier would-yield sieges often succeeded and both targets were
  sometimes taken. Match each proposed displacement to the armies needed by both tasks and their deadlines.
  Verify that the better task could use the released force and that holding both objectives was infeasible.
- [ ] Other strategy questions are in [CANDIDATES.md](docs/strategy/CANDIDATES.md). Also investigate veteran
  Militia / Border Defense research under pressure, force peace for a besieged main base, contact tension step 3, intel
  memory, peace gate part 2.

## Open implementation checks

- [ ] Live verification of diplomacy callbacks and steering. In `roleplay_adviser`, check the first ban lookup,
  a replacement's separate scorecard window and a manual rules edit while a capture stays active. Check that the
  adviser sees actual `dstat` changes for either party and no peace on a refused offer. In `vsvanilla`, updates
  to a vanilla actor should get `gack` rejected for faction. Interrupted trade and declaration paths use offline
  fault injection. No live evidence yet for these changes.

The [policy](docs/AI-POLICY.md) describes the current code. The following questions still need live evidence.

- [ ] **Pilot first.** Inspect an existing matrix with `bench.py status NAME` or create a fresh one with
  `bench.py new NAME --tier pilot --vanilla`. Inspect the plan before scheduling runs. Verify initial
  stocks, actual seats and slot difficulty. Two runs can check setup but may cover only one arm.
  Use comparable horizons and multiple seeds for play. See [benchmark limits](docs/TESTBED.md#measuring).
- [ ] **Forecast.** `fco` is committed (explicit units in full), `fco_t` timely (armies within T); callers still read
  `fco`. The forecast writes the launch record per structure (`sfo` `sft` `sfa` `sfv` `sfm`; the first judgement in
  120 s stays), read by `sact` at first contact, so Pillage (raid.py, no `sfc`) is covered if raid passes the attack
  flag (unverified: Pillage `sact` fo non-zero). `ft` is armies + cover + militia, `H` militia only: compare H with
  `ftm`, M with `fo` (`20261216-190930` ft/H med 3.65 is expected). If late armies explain Action losses, switch the
  explicit-units callers (tasks.py, hunt, strike, bkcamp) to `fco_t`. Committed stays full because of the Fremen
  Ashmon case (447 away, read 0 vs 0 at 75 s, aborted `weak`).
- [ ] **Victory.** Only `victory.py` sets level 2 (intervene); bkill has no assault edge. Kill days needed are fresh
  (43.75), finish (`VP_KILL_D` x lr x `VP_SAFE`) or run (x `VP_KEEP`, map `vpt`). The fast and raze L macro now grants
  8000 Hegemony (about 20200 total, inside the intervene window). Expected: disrupt for about 20 game days, then
  intervene (mode fresh, `kd` about 43), then run, then a `bcamp` campaign. Live: `mod log` Live checks victory line
  (vplan lvl equals the bkill level in force), disrupt/deny never lvl 2, a running campaign drops only when kd > el;
  the leader's rate stays at or below about 229 per day (watch for another unexplained +4400 jump).
  `VP_KILL_D`, `VP_KEEP`, `VP_DAMAGED` are untuned: measure setup, damage and healing.
- [ ] **Economy.** Compare `econ` cover with actual stock at upcoming obligations in normal starts.
  Separate one-off spending and temporary modifiers from persistent shortages. Include existing reserves
  before proposing a new one.

## Open: goals, steering, testing

- [ ] **Capture only.** Use a valid target from the current match. Check `gfx` weight, lead, waiting,
  progress and release against the director and competing actions. Trace the same target to actual ownership.
  Keep new verbs out of the transport until a consumer, completion condition and cancellation path exist.
- [ ] **Steering lifecycle** (offline replay tests pass: `test_goal_stale.SteerLifecycle`). Live, steered match with
  real latency: a village we just took is absent from digest `targets`; a phase event `to=N` shows `ph=N`; one
  `goal_done`/`goal_expired`/`target_invalid` per revision; `budget.left` rises after a rejected `gack`. Reload and
  superseded revisions are untested.
- [ ] **Steering impact.** Compare autonomous, random and provider runs on matched seeds and factions.
  Report digest size and delivery faults separately from target retention, cost and overall progress.
  A total structure increase can come from an unrelated capture. Open choices include audience, model,
  host, steered factions, stances, review budgets, digest source and scope of campaign control.
- [ ] Fast testing. Measure speed and rendering changes independently. Check game-time throughput, log
  volume and comparable outcomes. Run one match at a time on the shared installation.
- [ ] Mixed play: one manual human match (O only, no P, no `mod match`) to confirm no tick row carries the human's
  faction; the 1-vs-3 benchmark series against vanilla AIs (`vsvanilla`).
- [ ] Mod compatibility: run the `modded` scenario live (no `opcast` naming another faction's op, no crash rows). User decisions: ship a
  whole `data.cdb` or move the 16 value edits into the boot patch; whether `launch` auto-uninstalls a stale pack.
- [ ] Remaining `any` log tags (44 of 1818 fields): tag only where a reader needs it.
- [ ] Refactor steps (each needs one raze match, they change emitted layout): the three target pickers as one scan, the
  raze loop as classify-then-dispatch, one micro wrapper per site, `build_retreat` as stage emitters, per-go records.

## Coverage still needed

Reproduce the relevant case deliberately. If it does not occur, record the missing condition and defer
or change the scenario. An unexercised branch has no gameplay verdict.

- Rules: coalition pressure (BK_SPLIT), joint attack, urgent attrition, ETA clamp, Corrino Pyre, hero rebuild, air /
  drone / artillery styles, modded content, water by wind, stall ban, wonder steer, airfield first, slot reserve
  (`tresv`), Underworld HQ reserve.
- Armies: worn picks, desert chase, disengage vs contests, sabotage timing, resupply loop, rally claims, stealth at our
  village, anti-air counter, siege memory, far launches after a failed ride, stuck worm plans, concession reopen, capture
  guard, raid `behind`, Defense gate + doomed stay, rally reach, capture top-up (`drain` hold), Patrol `there`.

## Ruled out and constraints

- Launch patched games through Steam. Direct `D4X.exe` runs can report JIT failures even for working builds.
- Keep every emitted function's register frame under `bcheck.FRAME_BUDGET` (128 KB); inline trap handlers once grew one
  to 528 KB and the game quit at the first AI frame.
- Use `AIEntityGroup` for ArmyFight and live order scans, not `Unit.aiOrder`. Read contest state from the structure's
  siege component. Smuggler HQs in hostile zones do not count as home.
- Temporary armies leaving lost fights are deliberate vanilla behavior, unchanged by user choice.
- Do not revive data-only storm avoidance or power-loss cancel constants that no code reads. Console `report` is a
  static audit; shipped AI logging is stripped; release quickStart is disabled.
- A main base permits one faction's siege. Direct commands replaced the lead / supporter Raze order; members muster on
  their own land because waiting in enemy land drains supply.
- Older campaign runs overestimated arrival power. The current phase and ring gates use different measures.
  Check the active gate and travel before changing a ratio. Keep field defense distinct from base gun cover.
- Earlier evidence found no link between abrupt defense readings and backward phase changes. Recheck only
  if current traces show that connection.
- The retreat latch does not resolve per-army role changes. Raw micro-call percentages from old logs cannot be compared
  with change-only observations.
- Older investigations found no Smuggler micro-None anomaly, unbounded map leak, harvester re-entry into a hot field, or
  missing special-village reach. Do not reopen without new evidence.
