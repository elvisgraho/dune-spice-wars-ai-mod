# Current work

Behavior rules: [AI-POLICY.md](docs/AI-POLICY.md). Engine facts: [REVERSING.md](docs/REVERSING.md). Commands and
log rows: [TESTBED.md](docs/TESTBED.md). Done items are deleted, not annotated; git log holds the history.

## Status

- No behavior switches (user, 2026-12-16). A change is the behavior, a live match judges it, git reverts it. Only
  `VANILLA_FACTIONS` stays as config.
- Match `20261216-190930` (fast, 98 game min, build 19805a6): 0 `trap` rows (was 63 in `bkcamp`), no game exceptions,
  0 units eaten by worms, 68 oppression casts. But no base-kill campaign ran: the L macro's 14000 Hegemony put
  Atreides past `H_WIN` (el 1 day) within 2 game minutes, so every rival logged disrupt rej=kill (grant now 8000); the
  campaign, rotation and gate changes are still unexercised. Construction regressed (r=157 x4098, max 609 per pair).
- [ ] Match `20261216-195030` (build 7f52b93) is void: P was pressed while loading, Harkonnen stayed human, and the
  first council vote (g 600) waited for it. `match.ps1` now presses P after g > 0 and confirms `set_isAI` true for
  every seat (else exit 3), judges the boost by the scenario's `resAll` delta, and ends a match frozen 75 s (exit 4).
  Next match: driver log "P confirmed ..." and "late boost seen" with one L press; Harkonnen votes at g 600.
  Batch 2 and 3 are unjudged live.
- Pinned build 26892463. A match runs only through Steam; close the game before `testbed`/`install`.

## Next live checks

Run `.\mod.cmd testbed on fast`, then `.\mod.cmd match 13`, `.\mod.cmd log --strict`,
`.venv\Scripts\python.exe tools\razecheck.py <archive.log>`. Always read `trap` rows (`mod log --event trap`): each is a
rule pass aborted by an exception.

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
- [ ] Kit ops: Defense Sabotage on the base zone under the Breaches arrival condition, and base Supply Drop without
  the `BC_SD_LOW` gate. Live: `opcast` / `opfail` MGearSabotage why basekill; the zone target is unverified.
- [ ] Siege Incentives steering (`rules/research.py`): at plan level 2 vanilla's development scores get +1000 on
  SupportStructures if its unresearched chain (cost / Knowledge speed, each later item x1.036^steps) fits `el - VP_KILL_D / 1.5`
  days; Atreides has no such dev. Live: `rsteer` rows (why pick/late/nospeed/have/tree, rt% vs win%), 0 traps, chain researched after `pick`.
- [ ] Attribute damage to time on the base. `sfire` mb rows give hit time, target life tl/tm and armies inside 80 (ni);
  read target life lost per army-second in the same section. Direct raze targets the base. Check whether village defenders still intercept the approach.
- [ ] Not built from the kill plan: a kill ETA from measured base damage, the switching rule's "kill close" test, and
  the anvil (Plan B: strike when the defender's army `Da` stays under half its median for 60 s; `window` rows are the
  shadow).
- [ ] Siege order trace (`arm` rows, `uleave`): 33 real `removeUnit` leaves in `20261216-102437` remain to read.

## Open: commands and ownership

- [ ] Move + ArmyFight within 0.5 s: 526 pairs in `20261216-190930`, 437 vanilla micro/micro (two fights steering one
  army; Harkonnen #9767 x18). Only a Flee Move made the Attack site yield; now the Reposition site stamps `rpt` and
  `_attack_resend` skips for `REPOS_OWN_T` 2 s (site inferred from 0.5 s repeats, `dact` has no site tag). Live:
  `command_conflict` micro/micro near 0; no army left without a fight for long after repositioning. Left: spos re-send
  every `SPOS_T` 4 s equals `OUR_HOLD_T`, so micro's ArmyFight slips in at each re-send (~20 pairs); strike's own
  Move + ArmyFight (14).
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

- [ ] Liberates win rarely (12 of 89 resolved; Pillage 107/150, Annex 377/486). `20261216-190930`: 8 of 11 siege
  Waiting cancels with armies were `wfail` InsufficientSupply (vanilla's check, REVERSING "Raid vs vanilla supply
  check"; 4 Fremen Liberates 262-689 off our land, weakest army 87-300 supply); `sfc` pc 0, so not peace. Fix: one
  shared check `aimod_vsupc`/`aimod_vsup` (rules/world.py) used by raid's `aimod_raidsup` and both siege-join filters;
  a free drop no longer switches it off. `VSUP_PATH` 1.3 is fitted to 3 cases (vanilla cost 1.07-1.3x the straight
  leg); if cancels remain, read vanilla's own path cost instead of scaling the line. Live: Waiting cancels with
  `wfail` InsufficientSupply near 0, `trippick` rows rise; any other Waiting cancel has a `tcan` row (`w` site,
  `cba`/`usg`/`pc`; `w` numbering from the decompile, unverified). Action cancels (12): `sact` fo against M, ftm
  against H.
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
- [ ] Harkonnen army losses: 2-13 `odead` per match, 44 of 52 on Resupply after a mission. `20261216-190930`: 9 of 18
  were lone armies on a Move to an own village (likely Resupply) dying 220-314 from it, 5 with an ArmyFight on
  neutral militia or a `Renegade_Ship` 1-3 s before. `odead` now logs `oid`, `kl` (first `combatInfos` opponent),
  `ci`, `db` (to the owner's main base). Live: `kl` kind/owner on Resupply deaths (if mostly null with `ci` 0, hook
  `Entity.killedBy`, which gets the killer); if neutral militia or turrets, make the Resupply path avoid their cover.
  No `odead` row with `hp%` > 0.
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
- [ ] Operation reactions (unbuilt): wait / jam / pivot when a
  Cease Fire hits our siege target, retreat bias vs Sleeper Agent
  (OPS_SLEEPER_K 0.1), Probe Setup vs Fremen, a launch that waits for an op about to finish. Verify base-kill op
  timing and loadout purchase failures first.
- [ ] Task board is observational. Earlier would-yield sieges often succeeded and both targets were
  sometimes taken. Match each proposed displacement to the armies needed by both tasks and their deadlines.
  Verify that the better task could use the released force and that holding both objectives was infeasible.
- [ ] Other strategy questions are in [CANDIDATES.md](docs/strategy/CANDIDATES.md). Also investigate veteran
  Militia / Border Defense research under pressure, force peace for a besieged main base, contact tension step 3, intel
  memory, peace gate part 2.

## Open implementation checks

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
