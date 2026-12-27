# Current work

Behavior rules: [AI-POLICY.md](docs/AI-POLICY.md). Engine facts: [REVERSING.md](docs/REVERSING.md). Commands and log rows: [TESTBED.md](docs/TESTBED.md). Done items are deleted, not annotated; `git log` holds the history.

## Status

- **HEAD:** Step 30 (following `d888427` rule-size refactor) — `check_rule_size` 239/239 PASS, `bcheck` 0 issues across both boots, `namecheck` 0 issues, `test_log_schema`/`test_emitted_sections_run`/`test_namecheck`/`test_inject_sources`/`test_scenario_config` all PASS. Pinned game build `26892463` (Steam launch only; close game before `testbed`/`install`).
- **Latest verified live (`corrino-dom`, all 4 wincons enabled):**
  - **Match #63 (`6779f8d`):** Corrino Hegemony win at `g=8,206` + solo `Carthag` base kill.
  - **Match #64 (`b1fd7b9`, `20261227-070441-a9ff4898-d05b4ef91b.log`):** Corrino Hegemony win at `g=8,435` + solo `Tuek` base kill.
  - **Match #65 (`6666431` / Step 29 `e5f4b64`, `20261227-090923-24c60a70-9c2d552f0b.log`):** Loss — Vanilla Insane Atreides Economy win at `g=6,799` (`HEALTH OK`, 0 invalid rows). Step 29 passed all exercised checks (0 `vdec` flips, 0 3-front DMZ wars, 0 cell churn, 2/2 assassination detections / 1 defeated, 0 `tdem` rebuild loops, 0 `h=0` refuges / mod `Resupply` strips, 0 Corrino worm deaths). Exposed CHOAM emergency cutoff (`px > 600`), 2,100 s CHOAM buy freeze, Phase-0 supply/Authority stall, Base #2 Mode B on early `PLAN_LEVEL == 0` skirmish, Session 9 `DiplomaticCongresses` free-vote fumble, `C_Frigate` `Flee`/`AAEscort` loop, `Main_ChoamBranch` slot lockout, and vanilla `Investigate` stealing `Resupply` units.
- **Major shipped waves (Steps 24–30):**
  - **Steps 24–29 (`d2fd7b4`..`e5f4b64`):** `shipbrain`, `deployunits`, Fuel Cell reserve, assassination overhaul, combat/diplomacy hardening, early-game optimization, Match #64 P0/P1 fixes.
  - **Refactor (`d888427`):** Split `bkcamp/shared.py` (`bkcamp/orphan.py`), `pairs.py` (`paircost.py`), and `micro.py` (`microflee.py`) — byte-identical boots, 239/239 modules `<= 1,300` lines.
  - **Step 30 (unrun live):** Match #65 root-cause fixes — emergency CHOAM `block` ceiling, mid-game CHOAM buy freeze & incremental Corrino buys, `DiplomaticCongresses` `again`/free-vote `topup`/`realloc`, relaxed `tin why=auth` & CHOAM-emergency Solari trades, Phase-0 `afocus` guard, CHOAM `DENY` & `footcap` lock, Supply Drop stepping-stone reach & Phase-0 `C_Frigate` Airfield, mid/late Water boost, Base #2 Mode A at `PLAN_LEVEL == 0`, `C_Frigate` `Flee`/`AAEscort` loop fix, `Main_ChoamBranch` slot reservation, `gear` unit-availability guard, and `Investigate` vs `Resupply` protection.
- **Stable foundation:** Delegated steering v4 (`gcap {rq: 7, cmd: 63, v: 4}` live-smoked), `combatreview v5`, `bcheck argtype`, public-only coalition forecasts.
- **Environment:** `testbed off` clears macro slots (`mod.clean_macros`); human-vs-AI play and the multi-seed release gate are unrun.

## Next, in order

1. **Live-verify Step 30 across diverse enemy rosters (`corrino-fev`: Fremen/Ecaz/Vernius + `corrino-dom`: Atreides/Harkonnen/Smugglers, all 4 wincons enabled):** verify CHOAM blocking/buying, Phase-0 mobilization, `C_Frigate` stability/Airfield, `Main_ChoamBranch`, `DiplomaticCongresses`, and `Investigate` vs `Resupply`.
2. **Strengthen competitive diplomacy, cooperation & betrayal fundamentals:** evidence-based `_bk_split` diversion checks, unified multi-front war capacity across `pairs`/`dmz`/`_war_ask`, and observable relationship/reciprocity/pivot logic.
3. **Fix remaining late-game macro items:** repeated `NotEnoughArmies` Annex fallback to capturable alternatives; verify other wincons & factions (Political/Economy/Assassination + Ecaz/Vernius/Fremen baselines).
4. **Concentration beyond base-kill & release gate:** evaluate decisive village/field combat concentration after baseline win-rate checks, then run the multi-seed release gate (`tools/revcompare.py`) and a human-vs-AI match.

## Open

### Confirmed open issues

- **Match #64 P2 macro:** CHOAM under-investment during long `active_l2` base-kill campaigns; late Authority hoarding (`>= 250`).
- **Rule size:** `bkcamp/shared.py`, `pairs.py`, and `micro.py` exceed 1,300 lines (`casting.py` is at 1,299).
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
