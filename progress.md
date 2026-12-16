# Current work

Behavior rules: [AI-POLICY.md](docs/AI-POLICY.md). Engine facts: [REVERSING.md](docs/REVERSING.md). Commands and
log rows: [TESTBED.md](docs/TESTBED.md). Done items are deleted, not annotated; git log holds the history.

## Status

- No behavior switches (user, 2026-12-16). A change is the behavior, a live match judges it, git reverts it. Only
  `VANILLA_FACTIONS` stays as config.
- Everything built since match `20261216-152618` (`fast`, map seed 5705907) is unjudged live. Best base result so far:
  Arrakeen 89.5% (healed back to 100%); no main base has been razed.
- Pinned build 26892463. A match runs only through Steam; close the game before `testbed`/`install`.

## Next live checks

Run `.\mod.cmd testbed on fast`, then `.\mod.cmd match 13`, `.\mod.cmd log --strict`,
`.venv\Scripts\python.exe tools\razecheck.py <archive.log>`. Always read `trap` rows (`mod log --event trap`): each is a
rule pass aborted by an exception.

- `.\mod.cmd check-worm` (scenario `wormtest`): pass is exit 0 (3 warned episodes per order kind). Read: Resupply kept,
  release moves only in Regroup, nobody eaten while held, `wfree` rows (they name the failing hold test when vanilla
  micro still commands a fleeing army), `ownrel`, `stay` why capture, `dstop` by `src`.
- `.\mod.cmd check-lardah`: still inconclusive (the pin fires but the footcap picked Sablat: Authority starts at 500
  although lardah.json says 1500, so the pin fails FF_AUTH). `"resourceCaps": {"Authority": 1500}` is built, not live.
  Rerun on a clean tree; check `snap` g 0 Authority 1500, `bcamp act pinx` rows, then `footcap` at Lardah, then `wesc`.
- Fast match, base kill: `kstrike` s / why / ring / nm (s well under 300), `kring pen 0`, `direct` n > 0 after a commit,
  `in80` near 0 before it, `bcp` rows, `window` rows, `hdead n:1`, `mudead`, `capyield`, razecheck siege rate and armies
  lost per 1% of base.

## Open: base kill

Judge by armies lost per 1% of base life (a kill needs about 0.3), not by the final base percent.

- [ ] Kit strike commit quality (152618): (1) the Da bar commits at 0.22-0.30 x M on one near member, partners stay
  500-800 out; (2) no strike in the last 66 game min (phase bars compare against D with the 600k gun cover while M
  falls); (3) the damage is not held: 1-3 armies inside lose to base healing and the ring is not refilled. Built: ring
  bar 0.4 x the strongest member's M, one shared Dg, phase bars on Da. If every commit still times out, lower
  `BC_KS_RING_M` toward 0.3. Not built: the striker / screen split.
- [ ] Wave hold (2026-12-16): while the raze is live, a fight within 300 of B with a wave army holds at RETREAT + 0.01
  with no lower bound (DR_RETREAT_ADJ deleted); the go ends on `kitend`, `rot` or time caps. A `retreat` row's `adj` is
  logged before `bkdr` and the hold. Live: wave `retreat` rows without a same-tick `stay` wraze (25 of 54 in 152618,
  target ~0); `kitend` armies lost per 1% base life; if damage falls, revisit the hold.
- [ ] Ring gather before the commit: `bcdr` isn't live yet, so the vanilla retreat can still pull ring armies off. Read
  `retreat` rows (wave 0, within 310 of B), `in80`, `uleave` between the first `kring` and `kstrike`; if armies are lost
  there, give the ring claim its own hold, else close.
- [ ] Rotation (`rotate.py`): all 3 exits in `20261216-122625` died within 13 s (0% survival, bar 60% `safe` and back
  `in` within 120 s). Delete `rotate.py` unless a live match clears the bar.
- [ ] Kit ops: Defense Sabotage on the base zone under the Breaches arrival condition, and base Supply Drop without
  the `BC_SD_LOW` gate. Live: `opcast` / `opfail` MGearSabotage why basekill; the zone target is unverified.
- [ ] Siege Incentives multiplies after armor (Trooper 5 -> 7.5), so it is worth only its face value; vanilla weights it
  only for Statecraft AIs. Proposed, needs a user call (always on, every AI): `development.SupportStructures.aiWeights`
  `+{value: 40}`. Scenario key `grantDevelopments` pre-grants it (unverified live).
- [ ] Base damage is not measurable per army yet: hit time on the base, base life under 1%, units per army. Wave
  sieges of turret villages (Damha 70 from B, inside the 80 gun range) pin the wave outside the guns; the latch skips
  them since 2026-12-16.
- [ ] Not built from the kill plan: a kill ETA from measured base damage, the switching rule's "kill close" test, and
  the anvil (Plan B: strike when the defender's army `Da` stays under half its median for 60 s; `window` rows are the
  shadow).
- [ ] Siege order trace (`arm` rows, `uleave`): 33 real `removeUnit` leaves in `20261216-102437` remain to read.

## Open: commands and ownership

- [ ] Command conflicts (hero #7729 got Move and ArmyFight within 0.5 s six times; 110 conflicts in 141526: strike vs
  vanilla ArmyFight 24, campaign Move vs vanilla Move 18). Candidates, each needing a traced stable army id first:
  `_do_on` (our ArmyFight / ArmySiege) stamps no `ourmv`, so micro's hold doesn't cover it; militia target switching
  bypasses same-target suppression; melee armies chase ranged targets more than 120 away; a suppressed Flee Move can
  still reset `lastMicroChangeTime`; strike and vanilla micro pick different targets and restart together after `done`.
  Tool: `tools\ownership_report.py LOG`. Vanilla callers other than `unitMicroManagement` are untraced (add a
  per-caller `doAction` trace only if a worm death or conflict points at an order phase's Move).
- [ ] `removeUnit` cancels the whole order before phase Action, so a one-army extraction from a Patrol / Resupply /
  Defense order is unbuilt (remove from `units` and `unitPaths` together). Until then rally leaves multi-army orders
  alone. Accept: `whole.rally` 0 in `ownership_report`, `rally` rows not below half of baseline.
- [ ] Rally timeout commit sends a strung-out force; a village is conceded at a near-even 0.9-1.0.
- [ ] Mission ownership tie: a match where a vanilla Defense or Patrol pick ties an owned member (`claimx` held == ask),
  to see the tie kept. Campaign members stay listed in vanilla Smugglers Patrols (`capconflict`); the Patrols never
  commanded them.
- [ ] Press launch: 0 of 42 presses became an order in 141526. Built: one `_launch_ready` / `_press_reach` for pick,
  keep and raid. Accept: launches within 30 s of a press; `strat` drops by `why` and `rw`. Annex-mode presses are
  untraced.

## Open: other behavior

- [ ] Liberates win rarely (8 of 41 over 10 archives): 21 never reach Action (Regroup cancel 11, Waiting refusal 5 for
  targets beyond LIB_REACH 450, Engage 5); of 20 in Action 7 end in fight retreat and 5 in siege lost. Failed targets
  are retried with no cooldown. Do: an army-id trace per Liberate, then the Regroup jams, then a per-target cooldown.
- [ ] Order balance spikes after the militia dies (enemy 0 -> 138.5M); `fight` me% counts expiring temporaries.
- [ ] Turreted enemy villages kill far more than measured (cover priced by turret power); warzone vs order balance
  disagree in captures; no reinforcement of a running siege; raid relief underestimated.
- [ ] Oppression (`oppress.py`): a pick is kept only at village production >= `opp_floor` 400 and never on an Office
  of Order village. Live: `opick` p / pay, `econ` vo / ve, rebel armies per match, Harkonnen `soln`. The floor may stop
  nearly all casts; Cron Vatia / Feyd bonuses not valued.
- [ ] Harkonnen army losses: 2-13 `odead` per match, 44 of 52 on Resupply after a mission. Missing: the killer and an
  `oid` on `odead` (28 of 52 had no army in view).
- [ ] O-waz: the director canceled a liberation after counting ~230k nearby renegade raiders not targeting Harkonnen.
  Check whether neutral-raid threat is too conservative before changing shared queries.
- [ ] Operation reactions (unbuilt, spec in git history of `docs/OPERATIONS-PLAN.md`): wait / jam / pivot when a
  Cease Fire hits our siege target, leave Orbital Strike / Toxic Vapors zones, retreat bias vs Sleeper Agent
  (OPS_SLEEPER_K 0.1), Probe Setup vs Fremen, a launch that waits for an op about to finish. Verify base-kill op
  timing and loadout purchase failures first.
- [ ] Task board: shadow only (`BOARD_LIVE = ()`). 14 matches: of 63 would-yield launches the yielding siege won 86%
  (77% for all 686) and in 31 the faction took the winner's target too. Needs a value term the yield can win on and a
  shadow match where yields precede failed launches.
- [ ] Backlog of ideas that need log evidence first: [CANDIDATES.md](docs/strategy/CANDIDATES.md). Also: veteran
  Militia / Border Defense research under pressure, force peace for a besieged main base, contact tension step 3, intel
  memory, peace gate part 2.

## Open: 8-agent program (user, 2026-12-16)

Landed and unjudged: 1 strategic commitment (press keep counts the order's armies plus spare armies), 2 army ownership
(`ownership_report`, `RALLY_KEEP_GROUP`), 8 benchmarks. Queued until those are judged: 3 combat forecast (deliverable
power: arrival, health, supply, interception; one forecast for launch / continuation / retreat), 4 victory planner
(extend `bkill.py`: our fastest route vs opponents' projected wins), 5 objective selection (gain, success chance,
losses, opportunity cost; arbitration in shadow), 6 economic forecast (`efc.py` logs `econ` only), 7 LLM steering.

- [ ] Benchmarks (`tools/bench.py`, TESTBED "Benchmark"): next `bench.py plan pilot --limit 2 --run` (does rotation
  move bases, snap g0 Solari 1000). No victory row exists in logs; elimination detection is unverified.

## Open: goals, steering, testing

- [ ] Goals (`mod goal set ...`): capture weight, Authority hold and the high-goal lead are built. Live-check the lead
  (`mod goal set Atreides 1018 --priority high`: `gfx lead`, then `ascore` tgt 1018), the lead against the director's
  pressed village, raid / liberate conflicts on a goal target, then the verbs `defend`, `pressure`, `recover`.
- [ ] LLM steering (`mod.cmd steer`, TESTBED "Steered match"): a live steered match, `random` provider first, then
  `claude`. Pass: digest under 4 KB, every edit has `expect` and a `hit` / `miss`, one goal runs accepted -> owned, 0
  traps. Promotion: over 5 matched seeds the steered arm beats the random arm and is not worse than the bot alone.
  Later: guards inside the game (dwell, flip, budget), a research-domain queue, doctrine / ops preferences. User
  decisions open: who the LLM is for, model and host, steered factions per match, closed stances vs numeric knobs,
  dwell / budget numbers, digest source (derived from rows vs a game-written snapshot), research default list, whether
  it may touch the campaign.
- [ ] Fast testing: `fast` (speed 8 + `noRender3d`) ran 5.5 game s per real s against 3.4 at x4, play kept its shape.
  Not done: split the two levers (`fast8` alone), a savestate start at game 8-10 min, 2-3 parallel game instances, a log
  trim.
- [ ] Mixed play: one manual human match (O only, no P, no `mod match`) to confirm no tick row carries the human's
  faction; the 1-vs-3 benchmark series against vanilla AIs (`vsvanilla`).
- [ ] Mod compatibility: triage the bcheck `untrapped` findings; run the `modded` scenario live (no `opcast` naming
  another faction's op, no crash rows). User decisions: ship a whole `data.cdb` or move the 16 value edits into the boot
  patch; whether `launch` auto-uninstalls a stale pack.
- [ ] Remaining `any` log tags (44 of 1818 fields): tag only where a reader needs it.
- [ ] Refactor steps (each needs one raze match, they change emitted layout): the three target pickers as one scan, the
  raze loop as classify-then-dispatch, one micro wrapper per site, `build_retreat` as stage emitters, per-go records.

## Coverage still needed

Trigger a case deliberately before changing its rule; drop it after three matches without coverage.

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
- Base kill: do not tune BC_KILL, BC_POT, BC_KEEP, BC_M_R, the latch radius or the retreat window (the ratio they bar
  cannot open a kill); do not synchronize by walk timers or besiege turret villages inside a go; Defense Breaches
  without mass, or a go without the kit, wastes both. A higher entry bar can't help (M/D never reached 1.5). Logged M
  overstates the wave 2-3x.
- Fog-driven defense swings do not move campaign phases (27 of 1470 D readings jumped 1.5x, none preceded a backward
  phase change): no smoothing needed.
- The retreat latch does not resolve per-army role changes. Raw micro-call percentages from old logs cannot be compared
  with change-only observations.
- Older investigations found no Smuggler micro-None anomaly, unbounded map leak, harvester re-entry into a hot field, or
  missing special-village reach. Do not reopen without new evidence.
