# Current work

Behavior rules: [AI-POLICY.md](docs/AI-POLICY.md). Engine facts: [REVERSING.md](docs/REVERSING.md). Commands and
log rows: [TESTBED.md](docs/TESTBED.md). Done items are deleted, not annotated; git log holds the history.
Last checked against archives: `20261217-221611` (build 5930df2, killplan), `211827`, `173548`.

## Status

- **Architecture & refactor wave (`adf280d`..`12569b3`, all built & verified offline; `REFACTOR-PLAN.md` completed and removed):**
  - **Pre-refactor fixes:** `mod.tool_hash` now hashes `docs/strategy/DOCTRINE.md`, `docs/strategy/ARMORY-OPS.md`, and `work/data.original.cdb` (`adf280d`, `test_tool_hash.py`); extracted `_emit_npstage` into an emitted helper in `rules/bkcamp/__init__.py` (`cc07b12`, restoring `lardah` frame capacity — `bcheck` 0 issues on default, `lardah`, `killplan`, `vsvanilla` at 478 funcs / 373,213 default & 373,630 `lardah` ops, `test_bk_npstage.py`; live check open: observe `nrel`/`nowar`/`bcmem`/`dact` across a truce and renewed war); deduplicated `econjoin`/`tradeledger` archive reader onto `logdata.load_prepared` (`f6e88f3`, byte-for-byte CLI parity on `190130`); unified `FactionInterface` session reset on changed `gsess` token + monotonic `RequestBook` ID coordination (`72c25a6`, `test_steer_session_reset.py`).
  - **Byte-identical pure refactors (each verified individually via `bhash --check` exact SHA-256 on both boots, `logschema` 357/563, `check_rule_size` 202 modules <= 1,300, and unit/Probe tests):** extracted `rules/hegvalue.py` + `rules/siegeforecast.py` breaking the `siege`/`hegfinish` cycle (`8d16462`, `siege.py` 1,347 -> 1,241 lines); extracted `_emit_go_claim_renewal` in `bkcamp/go.py` (`a4b6baf`); shared `_shell`/`_call_orig`/`_nul`/`_false`/`_zero` in `rules/wrappers.py` across `combatobs`/`dipobs` + 11 consumers (`4a3db45`); moved `_pannex_holder`/`_pannex_ok`/`_pannex_call` out of `common.py` into `rules/pannexpolicy.py` (`5b1fb71`); replaced all remaining wildcard imports in `behave.py` and laid out `build_chain` phases (`f1628af`); removed `commands.DACT` and scoped `cx.helpers` to `_install` (`1d5051b`); stopped unconditional `work/crumbs.json` writes in `install` and bound `crumbs` to installed boot records in `mod.patch_boots`/`cmd_log` (`12569b3`, `test_scope_diagnostics.py`).
- **Base-kill conversion fix wave (built & offline-verified, pending live `killplan` + `normal` match; `namecheck` 0 issues, `bcheck` 0 issues both boots at 477 funcs / 373,211 ops, 303/303 unit tests OK):**
  - **`bkcamp/go.py`, `gobasis.py`, `phase.py`, `raze.py`, `muster.py`, `ring.py`, `screen.py`, `sdrop.py`, `victory.py` (`b2245e7`):** Fixed `go.py` `strc` zeroing `GO_PW`/`gprs`, `gprs`/`dr_wv_ok` ring-only blind spot excluding near-base armies (`kstrike` had fired 0/13 on Dec 19), stale cross-base `GO_PW`/`GO_APPR` posts (`GO_PW_B`/`GO_APPR_B`), `kring` non-sand preference (`ring.py`), multi-member Phase 1 `mm_` vs `mc` deadlock + `keta` `same_base`/`areAtWar` filter (`phase.py`), `raze.py` `_route_move` hop `_march_admit`, `muster.py` `cfhold` `ffv` bypass, `sdrop.py` pre-/post-strike base-kill timing, and `victory.py` overdue `asm` clamp (`test_bkcamp_kill_conversion.py`).
  - **`focus.py`, `strike.py`, `leave.py`, `heal/picks.py`, `heal/retreat.py` (`27c828d`):** Gated campaign focus and `ArmySiege(be)` on active `bks.STRIKE`, capped `focus` enemy distance at `BK_ENGAGE_R=70` and fixed `fgrp end` on empty groups, stopped `strike.py`/`leave.py` from pulling pre-commit ring armies into base guns, and un-gated `bks.march_member` Resupply/supply-penalty immunity from the 8 s `CLAIMED` TTL (`test_focus_and_march_guards.py`).
  - **`opsbrain/buying.py`, `ballotviews.py`, `cgwar.py` (`2d71be9`):** Restored pre-`kit_due` `KIT_KEEP`/`KIT_NEED` Intel reserve (`526257a` regression, keeping `MCeaseFire` spared when `due=False`), suppressed ephemeral DMZ/racer peace credit in `aimod_cgwar`, and penalized Diplomatic Congresses votes that end an active coalition assault (`test_kit_reserve_and_congress.py`).
  - **`join.py`, `strategypush.py`, `tasks.py`, `solcarry.py` (`d643906`):** Enabled `sengcut` (`SIEGE_KEEP_BAR`) on neutral villages + `rc='sinc'` recognition in `strategypush.py`, yielded distant non-main-base `Defense` and fixed `Patrol` `capyield -> capconflict` fall-through in `tasks.py`, and prioritized non-defending cuts ahead of threatened village defenders in `solcarry.py` (`test_siege_capture_disband.py`).
- 19 December [LLM steering](docs/LLM-STEERING.md): **All 6 phases implemented and verified offline + live smoke** (`bcheck` 0 issues both boots at 477 funcs / 371,762 ops, 405/405 Wave B + 406/406 Wave A tests OK; live `normal` `20261219-194701` (`4b07312`): HEALTH OK, 0 exceptions/traps, 136,405/136,405 core contracts `invalid=0`, 17.9 min / `×6.5`, `gcap {rq: 7, cmd: 63, v: 4}`, `gfar-mobilize` reached `muster`/`go` on both `Tabr` (`gather arr=782k`) and `Arrakeen`, `dlead 28/28` refused, CF-4 `probable_miss=0`; live interactive human/provider checks deferred for later):
  - **Phase 1 (`f038ee2`):** Schema-declared integer normalization (`tools/steer/normalize.py`) across live/replay/catch-up, >4 MB backward `gsess` catch-up, single-pass menu reading, frozen immutable menu snapshots & deadline capping, explicit `adopt_session` with per-slot `baseRevision` reset and stale-session rejection under lock, 4,096-byte `CapacityError`, `conversation_rev`, ack-gated cancellation, v4 `command` envelope (`test_llm_p1_delivery.py`).
  - **Phase 2 (`586dcf5`):** v4 `command` slot (`goalcmd`, `gcap.cmd` bit 1 = `pledgeVote`) in `rules/goals.py` + `rules/councilpledge.py` (`council.py` 1,293 lines, `councilsteer.py`, `ballotreq.py`): pre-opening registration, `EResolutionChoice` identity matching, snapshot/restore + discretionary reclaim, multi-pass protection & `maxInfluence` enforcement, v3 conflict guard, commit/close `getPlayerVoteDetails` verification (`test_llm_p2_voting.py`).
  - **Phase 3 (`7d3fa44`, `6bc5ea4`):** v4 `quoteTrade` (bit 2, read-only exact Normal resource quote with War/leader warnings & `TR_RESV`+`CN_PLG` accounting) and `commitTrade` (bit 4, 1-turn send or single-use reversed incoming preapproval) in `rules/tradepledge.py` (1,294 lines), `aimod_tcmd` reconciliation/send ahead of autonomous trade in `behave.py`, directed-pair settlement receipts (`TR_RCPT` with full float `ot` & monotonic `att`), and single-decision `dipobs` `dlead` bypass (`TR_AUTH`; `test_llm_p3_trade.py`).
  - **Phase 4 (`00bd2c3`):** v4 `seekTruce` (bit 8), `keepPeace` (bit 16), `reviseDecision` (bit 32) in `rules/peacepledge.py` (981 lines), unified protection via `roleplay.aimod_rpban` + `pactkeep.war_intent`, `PK_PLEDGE` Normal pact routing in `pairs.py`, preapproved exact bilateral pact acceptance in `peace.py`, stale war-wake clearing on activation & expiry, and immediate betrayal release (`test_llm_p4_peace.py`).
  - **Phases 5–6 (`6c33bb8`):** Unified 11-operation faction-scoped `steer/interface.py` (`FactionInterface`, `HostPermissions`, `BudgetLedger`, grounded `reply()`), `steer/personas.py`, `steer/dialogue.py` (routing, spoofing/audience isolation, bounded per-speaker queue, `DialogueCoordinator`), `DialogueProvider` family in `steer/providers.py`, private localhost skirmish `steer/chat_panel.py` (`--chat-port`), and stdio JSON-RPC 2.0 `steer/mcp_server.py` (`SeatControllerLock`; `test_llm_p5_p6_chat_mcp.py`).
- **Far-partner `gfar` mobilization (`c5597d5`, verified live in `killplan` `20261219-190130`):** HEALTH OK, 0 exceptions, 48,928/48,928 core contracts (`invalid=0`), **6.1 min (`×7.1` speed, `tick` 886.0 us/call)**. Escaped `phase 0 -> 1` in 10 s (`g860 -> g870`), reached `phase 2 (go)` at `g1200` with **0 `kgohold`** (`gather arr=666,348`), delivered **8.0% real Arrakeen base damage (`100% -> 92%`, furthest assault in cache)**; `agmove` secured Harkonnen `ISpaceGuild` 0.5 s after coalition start; `sdrop act=cast why=foot` fired across all 3 coalition members; `gcap {rq: 7, cmd: 1, v: 4}` verified live.
- **Iteration 4 live `normal` match `20261219-174920` (`4c9d04d`: campaign Airfield foothold `62d0ada` + rally per-army slot test `6b46d1a`; bcheck 0 issues both boots at 467 funcs / 347,633 ops, 77/77 tests OK):** HEALTH OK, 0 exceptions, 127,064/127,064 core contracts (`invalid=0`), **16.9 min (`×6.7` speed, `tick` 975.1 us/call — fastest per-call yet)**, Atreides Hegemony win `g6752`. Verified live: `hegledger` `sk - au` **Fremen `+0.0` (MAE `7.3`), Harkonnen `+4.1` (`9.7`), Atreides `-6.7` (`10.5`), Smugglers `-3.8` (`11.0`)**; campaign Airfield built at Harkonnen's forwardmost foothold `Eyno` (`afield g5446/5507` -> `bstart g5641`) while rear `Tuoin` stayed `afveto spaced`; **0** `Patrol` cancel warnings; **`dwar on a partner = 0`** (3-way coalition peace at `g4980`); `dlead 13/13` refused; CF-4 `probable_miss = 0` (633 openings); only **6 total bad actions** across all 4 factions (lowest yet); CHOAM Atreides & Harkonnen `10.06%` (`keep 3, defend 2`).
- **Iteration 3 live matches (`6ffa855`: `bkcamp` `GO_PW`/`gobasis`/`BC_GOHOLD` + `hegledger` public Authority ledger):**
  - **`normal` `20261219-171421`:** HEALTH OK, 0 exceptions, 128,894/128,894 core contracts (`invalid=0`), **16.9 min (`×6.8` speed)**, Atreides Hegemony win `g6836`. Verified `hegledger` live (`sk - au` `+165..+334` → `-5.3..+1.1`), `dwar on a partner = 0`, `dlead 51/51` refused, CF-4 `probable_miss = 0`.
  - **`killplan` `20261219-172353`:** HEALTH OK, 0 warnings, 48,822/48,822 core contracts (`invalid=0`), **7.1 min (`×7.0` speed)**, `dwar 0`, CF-4 `probable_miss = 0`, all 4 factions ~`10%` CHOAM (`87` lots). Remaining `bkcamp` mobilization bottleneck surfaced in both `normal` (`171421`/`174920`) and `killplan` (`172353`): far partners (`Harkonnen`/`Smugglers`) stay `gfar` in `phase 0` when closer villages sit behind peaceful coalition partners or beyond `ms` supply reach (`nc=0, nl>0`).
- **Iteration 2 live `normal` match `20261219-165110` (`acc7b9e`):** HEALTH OK, 0 exceptions, 137,579/137,579 core contracts (`invalid=0`), 18.1 min (`×6.4`), 0 coalition-partner wars (`dwar` 15→7), CF-4 `probable_miss` 33→0.
- **Iteration 1 live `normal` match `20261219-163040` (`2b41017`):** HEALTH OK, 0 exceptions, 21.6 min (`×6.2`), Atreides win pushed to `g8072` (Fremen 46 Hegemony behind at 29,864), `dlead` 26/26 refused (`0` `fed_leader_trade`), `tick` `991.5 us/call`, `hook.field` `163.9 us/call`, `footalt` 3/3 `Liberate Success`.
- **Prior verified Waves 1–6 (`20261219-125941`, `e030732`):** `RenegadeControl` refusals 106→0, `Resupply` cancel loops ×30–57→0, CHOAM active (Smugglers 39.11% `route choam` in `120413`; Harkonnen/Atreides/Fremen/Smugglers 10–11% across runs), CF-1/2/3/4 live (`fgrp why: contest` ×18, overhead <0.3%), §4 perf (`tick` 100.5→56.4 s, `hook.field` 62.9→18.0 s, `unitMicroManagement` 31.9→5.4 s).
- Still open to verify live: `defdiv` firing on a real Defense vs marching Annex overlap, `bench.py compare` cross-revision check, and multi-seed / scenario diversity (`killplan`, `choamlead`).
- Pinned build 26892463. A match runs only through Steam; close the game before `testbed`/`install`.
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

- `182515` (normal, 07c724c), remaining open items (items (b)/(d)/(e)/(i) built above, pending live verification):
  (f) Atreides' finishing Annexes 800+ away (Nunin g6373, Alifras g6662) while Fremen took its Sablat (g6610, `cneed`
  `dm` 876): the finishing bar weighs no home-defence cost.
  (g) No joint strike on the leader: three coalitions g4730-6750, Fremen `footx` why 5 every sample, `vswait` g5715
  K 334k + gc 605k < need 1.22M while pooled P 1.33M sat at 12 places; each member waits on `K + gc >= need` alone.
  (h) Atreides' 14-19 free armies idle in capture mode g4770-5705 (`footx` why 4, Authority 6-108 vs `cm` 262-357).
  (i-tail) Separately, the `afu` `stuck` back-off held g5068-5220 with Authority 438-472 over the 444 need.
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

Strategy and diplomacy (`STRATEGY-FEEDBACK.md`, `AUTONOMOUS-DIPLOMACY.md`):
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
