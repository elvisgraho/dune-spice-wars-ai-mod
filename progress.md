# Current work

Behavior rules: [AI-POLICY.md](docs/AI-POLICY.md). Engine facts: [REVERSING.md](docs/REVERSING.md). Commands and
log rows: [TESTBED.md](docs/TESTBED.md). Done items are deleted, not annotated; git log holds the history.

## Status

- No behavior switches (user, 2026-12-16). A change is the behavior, a live match judges it, git reverts it. Only
  `VANILLA_FACTIONS` stays as config.
- [Behavior audit, 16 December](docs/AI-BEHAVIOR-AUDIT-2026-12-16.md) covers the installed `fast` build
  `6375ad89cfbbded4` through g=8100. Arrakeen reached 25,031/40,000 HP (62.6%) and healed to full.
  At least 63 campaign passes aborted. Check the backward jumps to `gap` before tuning assembly.
- Match `20261216-175800` (fast, 144 min, before the commits from bf0b58c on) took Arrakeen to 1.0% twice and it
  healed to 100%. `bkcamp.build_bk_campaign` trapped (Access violation) x63, 13:10-122:05. Not judged further.
- [ ] Stricter bcheck untrapped rule and dead-trap report parked in `C:\ct\w\bcheck-strict.patch`: it flags about
  40 sites per boot, mostly vanilla pass-through calls (vgate:137/139). Decide if those are safe before applying.
- [ ] Agents' ruff runs ignore F405, so an undefined name in a star-importing rule file passes (strike.py `b`,
  caught only by the build). Use explicit imports or stop ignoring F405.
- Pinned build 26892463. A match runs only through Steam; close the game before `testbed`/`install`.

## Next live checks

Run `.\mod.cmd testbed on fast`, then `.\mod.cmd match 13`, `.\mod.cmd log --strict`,
`.venv\Scripts\python.exe tools\razecheck.py <archive.log>`. Always read `trap` rows (`mod log --event trap`): each is a
rule pass aborted by an exception.

- `.\mod.cmd check-worm` (scenario `wormtest`). Exit 0 confirms coverage of three warned episodes per
  order kind. Check that Resupply survives, release moves occur only in Regroup and nobody is eaten while
  held. Trace repeated warnings, group losses and mission completion using `wfree`, `ownrel`, `stay` and `dstop`.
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

- [ ] In `20261216-152618` a member committed with partners 500–800 away. The base recovered from 89.5%
  to full health. The current build shares gun cover and uses field defense for normal phase checks.
  Separate a bad route, a weak gathering, a late ally and a blocked dispatch. Inspect which ring condition
  could have fired before changing it. Compare the next wave's arrival with the healing window.
- [ ] Check the wave hold against losses and time on the base. `retreat.adj` is sampled before the hold.
  Trace a member between `kring` and `kstrike` and through its exit. A retreat can save a useful army.
  Check whether it was premature, necessary or caused by a conflicting command before adding a hold.
- [ ] All three observed rotations in `20261216-122625` died within 13 seconds. Match exits to health,
  path safety, time under fire, return and replacement cost. Compare against similar exposed members
  and repeat across seeds before deciding whether rotation helps.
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

- [ ] Liberates win rarely (8 of 41 over 10 archives). Regroup jams (14 of 115) were the stall clock; strike.py's Regroup
  wrapper now sets it to now. Verify: Liberate Regroup cancels with src checkRegroupOrder under 2%, none within 5 s of
  phase 3. Waiting refusals cost ~1.5 s each (`wfail` logs `sup` / `ld` to calibrate `trippick`). Engage 5, fight retreat 7, siege lost 5 are fight balance.
- [ ] Turreted enemy villages kill far more than measured: built `sfire` rows (rules/sdiag.py) and `scorecard.siege_fire`.
  Next match: `mod log --score` 'siege fire' pooled life/s per 1k cv on clean pairs (Adron 2026-10-04 implies ~24);
  reprice TURRET_H from it, then delete the item. No reinforcement of a running siege; raid relief underestimated.
- [ ] Oppression (`oppress.py`): a pick is kept only at village production >= `opp_floor` 400 and never on an Office
  of Order village. Live: `opick` p / pay, `econ` vo / ve, rebel armies per match, Harkonnen `soln`. The floor may stop
  nearly all casts; Cron Vatia / Feyd bonuses not valued.
- [ ] Harkonnen army losses: 2-13 `odead` per match, 44 of 52 on Resupply after a mission. Missing: the killer and an
  `oid` on `odead` (28 of 52 had no army in view). Live: no `odead` row with `hp%` > 0.
- [ ] O-waz: the director canceled a liberation after counting ~230k nearby renegade raiders not targeting Harkonnen.
  Check whether neutral-raid threat is too conservative before changing shared queries.
- [ ] Operation reactions (unbuilt): wait / jam / pivot when a
  Cease Fire hits our siege target, leave Orbital Strike / Toxic Vapors zones, retreat bias vs Sleeper Agent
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
- [ ] **Forecast.** Compare `sfc` estimates against selected units, arrival at first contact and relief
  before occupation ends. Trace whether the full-array path credits late units or the ETA scan includes
  unavailable reserves. Check whether the loss occurred before changing combat weights.
- [ ] **Victory.** Compare the level entering and leaving `emit_vplan`. Only intervene raises the level.
  Inspect `rej=kill` alongside an existing assault and whether the chosen action affected the threatened
  route. Estimate setup time, sustained damage and healing before using a kill deadline.
- [ ] **Economy.** Compare `econ` cover with actual stock at upcoming obligations in normal starts.
  Separate one-off spending and temporary modifiers from persistent shortages. Include existing reserves
  before proposing a new one.

## Open: goals, steering, testing

- [ ] **Capture only.** Use a valid target from the current match. Check `gfx` weight, lead, waiting,
  progress and release against the director and competing actions. Trace the same target to actual ownership.
  Keep new verbs out of the transport until a consumer, completion condition and cancellation path exist.
- [ ] **Steering lifecycle.** Compare the digest candidate cache with observed owner changes. Check a provider
  reply arriving after capture, a rejected or superseded revision and a reload. The game emits `gfx expired`.
  Verify exactly one terminal event per revision, including when a digest crosses expiry before that row.
  Compare guard acceptance, publication and `gack` before attributing an outcome or applying a lockout.
- [ ] **Steering impact.** Compare autonomous, random and provider runs on matched seeds and factions.
  Report digest size and delivery faults separately from target retention, cost and overall progress.
  A total structure increase can come from an unrelated capture. Open choices include audience, model,
  host, steered factions, stances, review budgets, digest source and scope of campaign control.
- [ ] Fast testing. Measure speed and rendering changes independently. Check game-time throughput, log
  volume and comparable outcomes. Run one match at a time on the shared installation.
- [ ] Mixed play: one manual human match (O only, no P, no `mod match`) to confirm no tick row carries the human's
  faction; the 1-vs-3 benchmark series against vanilla AIs (`vsvanilla`).
- [ ] Mod compatibility: bcheck `untrapped` now means a throwing op outside every `try_()` in a function reachable from
  vanilla (a wrapper's pass-through call of the original excepted); the first run on the stricter rule decides what is
  left. Run the `modded` scenario live (no `opcast` naming another faction's op, no crash rows). User decisions: ship a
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
