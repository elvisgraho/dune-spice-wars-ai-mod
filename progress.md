# Current work

Behavior rules and thresholds: [AI-POLICY.md](docs/AI-POLICY.md). Implementation facts:
[REVERSING.md](docs/REVERSING.md). Earlier match evidence:
[frozen archive](docs/archive/progress-log-2026-10.md).

## Status

- No behavior switches (user, 2026-12-16): all 38 bool switches are folded into the code (the judged-on behavior is
  the code; dead paths deleted), with ALL_ON / `Probe.all_on`, the bcheck all-on pass, scenario bools and on/off tests.
  A change is the behavior; a live match judges it; git reverts it. Only VANILLA_FACTIONS stays as config.
- Game-docs re-verification (2026-12-16): every agent batch was re-checked against GENERAL.md and the faction files.
  Wrong and fixed: econ upkeep pricing (the Harkonnen drop is Oppression: reverted; oppress.py keeps a cast only at
  village production >= `opp_floor` 400 and never on an Office of Order village; `econ` row logs nv/vo/ve); forecast
  scaled power by supply (supply is attrition: deleted); siege gate 1d window is walk 100 s + siege 180 s (Pillage 60,
  Atreides Liberate x1.1), main bases skipped; campaign-owned armies leave heal/retreat below LIFE_CRIT or 0.15 supply;
  board refusal removed (score has no siege time / owner pause / Authority cost); victory VP_KILL_D 35, `lost` plan
  removed; goal kinds cut to `capture` (pressure was capture renamed); BC_KS_FEED deleted (trickle into the guns);
  shared Dg and strongest-M ring bar; generic agents add IChoam / IField; Shuttle keep gated for vanilla factions.
  Live acceptance per change is in AI-POLICY / TESTBED. All unjudged live.
- Offline check (2026-12-16): 316 s -> 185 s by building once per unique piece (bcheck lints the suite's build, one
  shared vanilla parse, suite on hlboot, bcheck dx and bcheck-v once each; TESTBED "Check cost"). Passing: bcheck 0
  issues (dx, vanilla Atreides), suite 157 tests, lifecycle.
- Test memory (2026-12-16): a suite process reached 23 GB. inject.py kept each parsed game (~1.1 GB) in module dicts
  keyed by id(code) (`_SITE_INDEX`, `_FINDEX`), freed by `forget()` in a `finally` that `import behave` sat outside;
  with `gate_tick` cut from vgate.py every Probe build failed there, every test module retried, and each retry stayed
  alive. Fixed by design: the caches are attributes of the code object (they die with it), `forget()` is gone, and
  `Probe._cached` keeps a failed build's error instead of rebuilding. Proven: three failing builds in one process stay
  at 1.05 GB (C:\ct\w\leakproof.py).
- Match `20261216-152618` (fast, 30 real min = 135.5 game min, 18 switches incl. the 141526 fixes; PRESS_* and
  RALLY_KEEP_GROUP not in it; judged in `C:\ct\w\match-152618.md`). 0 traps / rfail / exceptions. Arrakeen lost
  10.3% (lowest 89.5%, healed to 100% by the end): 10x 141526, no base died. Works: kit strike (3 of 4 commits on the
  bar at s 15-50, was 4 timeouts; `kring pen 0`; `direct` n > 0 within 5 g of every commit; n80 before commit ~0),
  HDEAD_REPEAT (Sand-mara Resupply cancels 0.38 -> 0.10/min), STRIKE_REPOS_HOLD (its pairs 22 -> 0, but spos Move
  pairs now carry Move+ArmyFight: 0.47/min, was 0.31). Worse: siege completion fell for every faction, capture overlap
  0.14 -> 0.49/min, Harkonnen income negative, `lost` 21 -> 114 (88 vanilla AIUnits, 26 worm flee). Blocking the
  kill: (1) the Da bar commits on 0.22-0.30 x M, one near member (Fremen) passes it alone; partners stay 500-800 out
  (worm flee, home fights); (2) no strike in the last 66 game min: phase bars compare against D with the 600k gun
  cover while M falls (`urg` always True); (3) the damage is not held: 1-3 armies inside lose to base healing, the
  ring is not refilled during a go.
- Match `20261216-141526` (fast, 20 real min = 92 game min, every base-kill switch on; judged in
  `C:\ct\w\match-141526.md`). 0 traps. Arrakeen lost 1.0% (4.4 hp/min; baselines 2.3-11.7): no better.
  Working: BK_BREACH_KEEP (Breaches held 47 game min, was 5-7), BK_FIELD_HOLD (flip pairs under 60 s 7 -> 0 after
  razecheck's 0.1 s jitter rule), CAP_YIELD (capture overlap 65 -> 13), MU_DEAD_STAGE (muster Patrol loop gone),
  `gather` rows. Not working, each fixed behind its switch 2026-12-16 (unverified live):
  - Kit strike never committed on its bar (4/4 `timeout`): ring / D peaked 0.40-0.44 because D holds ~600k of gun
    cover. New second bar: ring >= BC_KS_DA_K 0.6 x Da (Da = D - Dg, floored at 0.4 D); the engaged defender was
    0.55-0.75 Da. The ring sat on the far side of B, so marches from staging passed 8 from the base (the stragglers
    that died piecemeal): the ring bearing now clears every member's march (`kring pen`), and a route hop inside 145
    of B is skipped. `direct` released no wave for ~2800 g because hunted ring armies read as fighting and left the
    `dpk` count: the isFighting filter is off under kit strike. New rows: `gather` Da/Dg/M/Mn/n/n80, `bcamp in80`.
  - Breaches gate: no bug. Its `noarmy` answers were right (the armies inside 80 were wave-0 stragglers); the cast
    came 10 s before the one real wave.
  - Sand-mara Resupply loop (35 cancels): the guard works; the loop is HDEAD_N=5 probes after each HDEAD_T expiry.
    HDEAD_REPEAT: a structure dead again within 1800 s is re-marked on its first cancel, duration doubles to 2400.
  - Move + ArmyFight flip on Fremen armies: strike `why camp` ArmyFight vs vanilla micro's Reposition Move.
    STRIKE_REPOS_HOLD skips only that Reposition while the strike is fresh.
  Next match must show: `kstrike why bar` with s well under 300, `kring pen 0`, `direct` n > 0 after the commit,
  `in80` near 0 before it, repeat `hdead n:1`, `mudead` and `capyield` rows, and base hp.
- Audit wave 2026-12-16 (3 audits, fixes behind default-off switches unless noted): order-Raze path, BC_NORAZE_T,
  bks CUT / LAUNCH_ORDER / MIN_SUP / TURRET removed; switches BC_TIMED_EXITS_NO_D, SD_RESERVE_PHASE (kept off in
  scenarios: drops become spendable outside a go), OPS_CAST_SKIP_CANCELLED, SLOST_PER_FAC, DEFENDS_SCAN,
  RALLY_CLAIM_GATE, RSG_ONE_ARMY. Default build changes: `_ratio` exact for short fractions (SUP_RESERVE 16.67 ->
  50/3, TEN_UP 0.06 -> 0.056, RAID_FAR, SD_EMERG, SELF_RACE x LVL_HYST), the sweep walks per-faction inner maps
  in one worklist loop, once per period (default build 168k -> 110k ops). Tooling: suite builds shared per boot
  (163 tests ~1.5 min per boot), crash-safe `mod.py` (staged boots, `pending` state; `save_state` refuses the
  real state.json while a test moved GAME: a test wrote fake boots into it once), heavy.py job object and `-f`,
  bcheck checks both boots and exits 1. Mod compat: unknown data warns and is skipped. Studies:
  [MOD-COMPAT.md](docs/strategy/MOD-COMPAT.md), [MIXED-PLAY.md](docs/strategy/MIXED-PLAY.md).
- The raze table is graded by `tools/razecheck.py` (2026-12-16). Three 20-min `raze` matches: far members passed
  (0 lone walks in 31-88 `farstage` rows; row removed). The direct raze's field target now outlasts fog: a kept one
  out of sight stays for `BC_FIELD_FOG_T` 20 s (before, 10 of 17 drops were fog flicker of an army still in range),
  and each drop logs `bcamp fdrop` with its reason. Flips under a minute fell 6 -> 3 -> 1. 0 traps, 0 invalid rows.
- A capture goal now steers the Annex choice (AI-REDESIGN step 9, `GOALS_USE`, 2026-12-16). An accepted `set`
  multiplies its target's Annex score by `GOAL_W` (normal 3, high 10) while the target is a candidate (`gfx`).
  Live (`wormtest` 03:13, archive `20261216-022230`): Atreides' top pick was Fremen's O-waz; a high goal on its
  cheapest other candidate Haddad (score 6) made Haddad the pick from the second scan on, Atreides launched an
  8-army Annex on it at g 1215 and took it. 0 traps, 0 invalid rows. Probes `test_goals` on both boots.
  An unaffordable goal target now holds (`build_goal_hold`): `aswap` leaves it standing and vanilla saves for it.
  Live (archive `20261216-023605`): Smugglers held Eygah 1265 for 15 game min (26 `gfx` wait rows), annexed
  nothing else and never afforded it, so a long goal can stall a faction (AI-POLICY "External capture goal").
  The `wait` row names the shortfall (`need`, `qty`). Live (archive `20261216-032427`): Smugglers held Hay-ur
  1239, which `aswap` had been swapping away, through 11 rows of Authority short 25 to 4, then annexed it (g 1245).
- Fog-driven defense swings no longer move campaign phases (checked 2026-12-16, no change). Since 2026-10-24
  the phase reads one shared D (trimmed mean of the members' fresh readings, `bkcamp/numbers.py`). In 22 distinct
  archives (2026-10-25 to 2026-12-16) 27 of 1470 consecutive per-base `bcamp` D readings moved by 1.5x or more,
  and none of the 30 backward phase transitions followed one: D at a drop was 0.97 to 1.46 x D at the phase's
  start, so the drops follow M. Scans `C:\ct\w\dswing.py` and `phflip.py` (not kept). Smoothing is not needed.
- Worm hold gap closed 2026-12-16: an army waiting out a worm inside a protected zone no longer gets a fight-micro
  command whose target lies in a zone the worm can strike (`aimod_wormnear` + `worm.worm_dest_open`). Before, Fremen
  2817 was walked across the zone border and re-fled 4 times in 25 s (00:40 wormtest, 4 of 9 let-through commands
  went to an army that fled again). `check-worm` 01:04 archive: COVERED, 36 episodes, 0 eaten, 0 of 14 let-through
  commands re-fled, 65,292 rows with 0 invalid, 0 trap rows.
- [AI redesign](docs/AI-REDESIGN.md) on Steam build 26892463. Steps 1-3 (recovery, campaign renewal, shared
  command handling) ran live on 2026-12-15. `check-lardah` exit 3 (inconclusive): Harkonnen took Lardah at 608.6
  through the campaign with no vanilla siege order, so the Engage-escape check cannot fire. That match exposed a
  step 4 double command and the step 5 Resupply churn. [Evidence](validation/lardah-capture.json).
- Step 4 (mission ownership) is enforced in source behind `OWNER_TIE`. A capture owns its members, and a tie
  keeps the owner. Safety exits (retreat, dying heal, extraction) release the member explicitly with `ownrel`.
  Probes pass on both boots. Live 2026-12-16 (wormtest 6 min, check-lardah): all 37 `ownrel` releases had
  designed reasons (30 reassign, 7 order after the claim lapsed) and no vanilla command reached a member while
  owned; no 65/65 tie arose, so the tie path is still unobserved live. The muster also no longer renews a member that sits
  in a live Resupply order away from our capture (`MU_REFILL_KEEP`, `stay` why refill). In the 16:30 `wormtest`
  match the Smugglers muster and `rsguard` walked 9 armies back and forth at Hay-ur, 63 stops in 206 s. The 18:16
  rerun had 8 Smugglers `rsguard` stops. Its Harkonnen and Fremen stops (26, 12) came from `rsguard` judging a new
  Resupply order by the previous order's best distance; `RSG_PER_ORDER` starts the best over per order (probe
  `test_rsguard`). Live in the 19:56 `wormtest` match: 7 stops for 255 Resupply orders, 0.027 per order against
  0.24 and 0.20 in the two matches before. Campaign members stay listed in vanilla Smugglers Patrols (`capconflict`, 125 rows,
  13 armies); the Patrols never commanded them, so ownership enforcement there is not needed yet.
- Step 5 (interruption) first slice is in source behind `WORM_KEEP_RESUPPLY`. Vanilla's fight retreat
  (`AIUnits.unitMicroManagement`) re-issues `Resupply(1,1)` every AIUnits tick, and our worm flee cancelled it later
  in the same frame (14 cancels in 26 s for one Fremen pair). Worm flee now keeps the Resupply, moves its armies on
  sand, and the release resumes a Regroup walk. Probes pass on both boots. Live (`wormtest` 18:16, COVERED: warned
  Regroup 8, Engage 9, Resupply 13, none eaten in an episode): worm flee kept every Resupply (the ones that ended were
  vanilla removeUnits), and all 17 release moves ran in Regroup ([evidence](validation/worm-test.json)). Patrol,
  Defense and lone Military orders still cancel; worm flee's stops and removals now log `dstop` too (step 7).
- Step 7 (command migration) first slice: every rule's order stop and army removal goes through
  `commands._order_change`, which logs `dstop` with the rule as `src`. Seen live in the 19:56 match (83 rows: disc
  abort 25, rally 21, drain 18, release 7, rsguard 7, hunt 4, one with no src). Worm flee, the last direct caller,
  moved too: its stop logs `worm.build_worm_flee` and so does the one army it takes out of a siege in Action
  (`test_lardah_capture`; putting back either direct call fails its test). `bcheck --commands` now finds
  `AIOrder.stop` / `removeUnit` outside the funnel only in orders.py's wrappers of vanilla calls (take-keep,
  heal-dead). Not yet seen live.
- Step 6 (coordinated escape) shadow is in source behind `WORM_ESC_SHADOW`. Worm flee logs `wesc` with its own
  escape point beside the best-scoring land point of its ring search, which penalizes points near another army of
  the same order. The flee still decides. In the first `wormtest` match 163 of 259 rows differed. Three Atreides
  armies in separate Resupply orders fled to one rock patch and were eaten together: the same-order penalty missed
  them. Harkonnen 1934 fled 7 times in 40 s to rock about 20 away and was eaten, while the shadow's best lay 35-55
  farther from the worm each time ([evidence](validation/worm-test.json)). Spacing now counts every army of the
  faction, whatever its order. `WORM_ESC_USE` lets the evaluator decide: the Move goes to its best point when that
  scores WESC_GAIN 20 above the flee's own (one ring of walk; 119 of the 259 rows gained that much). Probes cover the
  gain boundary, a point on the next ring, an army with no order and a throw inside the evaluator (the flee's own
  point goes out); an independent review found no blocker. Live in the 19:56 `wormtest` match (COVERED: warned
  Regroup 12, Engage 12, Resupply 12, none eaten in an episode, no game exceptions), the evaluator's point went out
  for 63 of 325 flees. Worm deaths fell to 3 and no bite took two armies (6 and 8 deaths, 1 and 2 shared bites in
  the two matches before). With 17 deaths over three matches that is p 0.08, consistent with step 6 but not proof.
  None of the 3 deaths followed an evaluator point as the last move. Fremen 2677 was sent back onto the sand by
  `strike`'s re-send after each of 4 flees; `STRIKE_WORM_HOLD` now keeps a strike's re-send and stop off an army a
  worm flee holds (probe `test_strike`). Live in the 20:18 match (COVERED: warned Regroup 10, Engage 12, Resupply
  11) no strike command followed any of 262 flee Moves within 5 s (9 of 332 at 19:56), with strike active (9
  starts, 152 ArmyFight). 3 deaths again, no shared bite. One (Fremen 2822) was in its episode: the lever spawned
  the worm beside it and it was eaten 0.9 s after the flee. One (Harkonnen 1952, no order) followed vanilla micro's
  Attack on a drone 4-5 s after each of 6 flees: micro's our-hold waits OUR_HOLD_T 4 s after our Move, a worm flee
  holds up to WORM_HOLD 20 s. `MICRO_WORM_HOLD` now keeps micro off an army `aimod_wormonly` holds (probe
  `test_micro_hold`). Live in the 21:03 match: no vanilla micro command reached an army that fled again within 20
  s of it (28 went out 4-20 s after a flee, each after the threat had passed); `ohold` logged 35 skips. The `dact`
  rows without `src` (12 ArmyFights, 10 Moves within 5 s of a flee at 20:18) are all vanilla micro: the hook
  traces only `unitMicroManagement`. `wesc` scores are logged truncated to integers, so a logged gain of 20 can
  sit on either side of WESC_GAIN ([evidence](validation/worm-test.json)). In the 22:00 match (`check-worm` exit 0)
  17 of 41 micro commands 0-20 s after a flee went to an army that fled again: Smugglers 2430 got micro's Flee
  Move 4 s after each of 4 flees with the worm 13-55 away, so `aimod_wormonly` answered false there. The `wfree`
  row (probe `test_micro_hold`) now names the failing test. `WORM_EDGE_M` passed live there: re-flees from a
  reached point 0.074 per flee (0.138 at 21:03), `deep` on 215 of 257 rock flees, 2 worm deaths.
- Step 9 (goals) first slice: the read-only file transport is in source behind `GOALS_READ`, on for the live check: the
  game polls `ai-mod/work/goals.json` every 5 game s, validates each update and logs `gack` / `gsess` / `gfile`; no
  AI decision reads it. `mod.cmd goal set|clear|play` writes the file (TESTBED "Goal transport"). Probes pass on
  both boots; with the switch off both boots are byte-identical. Review 2026-12-15: wrong-typed fields end in a
  `gack` rejection (tested), `--expires` is documented as absolute game time, and the parser's message can reach a
  `trap` row only with TRAP_LOG on (one file character). Live in the 19:56 `wormtest` match: `gsess` at g 0.08;
  a replace, two other factions' sets, an expired set (`rejected expires`) and a clear were acknowledged, and each
  rewrite logged the previous faction's goal once as `duplicate`. The first set (Harkonnen, written at `gsess`) was
  `rejected faction`: Harkonnen is the player's faction, AI only after the P macro at g 13. Relative to their write
  offsets the five later acks lie within 0.95 real s of each other, about one poll at x4. In the 20:18 match the
  play script logged its write times: each ack came 0.0-0.7 real s after its write (+-1 s: `gsess` pins the log
  clock to whole wall seconds; one poll is 1.3 real s at the match's 3.78 game s per real s). A 5488-byte file was
  logged `gfile size` once and not acked; the clear that shrank it was acked 0.3 s after its write. That match
  also read the 19:56 match's goal file at its first poll (Fremen and Atreides accepted at g 0.1): check matches now
  move a leftover `work/goals.json` to `goals.previous.json` before launch (`test_wormtest`).
- Base-kill campaigns reach attack windows, coordinate members, and cast Defense Breaches. A main base has not
  been razed in validation; the best recorded result left Arrakeen at 86% HP. Increasing sustained base damage
  remains the priority.
- Rule splits passed byte-identical build checks before logging changes. The rule-size check passes; module
  ownership and verification commands are in README.
- Log contract ([LOG-CONTRACT.md](docs/LOG-CONTRACT.md), 2026-12-15): the build declares every AIMOD row (206
  kinds, 323 variants, 517 log calls) and the reader checks each row's kind, fields and types against the build that
  wrote it. A field named `e`, `t` or `g` fails the build (the 21:03 `check-worm` exit 2 was pguard's `e` field).
  Live in the 22:00 `wormtest` match: the archive carried the build's schema, and all 60,709 rows were checked
  with 0 invalid. Event loss is not measured.
- Trap logging is on (2026-12-16). Every rule trap's handler calls `aimod_traplog`, which logs `trap` {src, err}
  at most every 30 s per rule. The first version crashed the game by growing one function's stack frame to 528 KB.
  bcheck and `test_frames` now cap frames at 128 KB. The first match with it found three rules throwing on every
  structure target (`micro`, `sweep`, `opsbrain`): SafeCast throws on another class. 92 casts now go through
  `B.as_a`, bcheck flags the old idiom, and a 6-minute match had 0 `trap` rows and 0 invalid of 37,370 rows.
- Focus-fire `focus` events are observed. Their effect on combat, the one-objective wave policy and the turret
  occupation guard remain unverified and need targeted checks. Do not infer success from event presence.

## Next match checks

Run with Steam running and the game closed. Both checks install the testbed, run a 10-minute Steam match in the
foreground, close it and check the fresh log. The testbed remains installed. Run `.\ai-mod\mod.cmd testbed off`
before online play.

- `.\ai-mod\mod.cmd check-worm` (scenario `wormtest`) spawns worms beside AI armies in Military Regroup, Military
  Engage and Resupply. Pass (exit 0): 3 warned episodes per kind. Then read the rows: a Resupply is kept (no Cancel
  churn), release moves only in Regroup, no army eaten while its order holds it on sand. Also read `ownrel`, `stay`
  (why capture) and `dstop` by `src` from the same log.
- `.\ai-mod\mod.cmd check-lardah`: exit 3 means no confirmed Harkonnen escape during Engage at Lardah (the
  2026-12-15 run was inconclusive: the campaign took Lardah without a vanilla siege order). Exit 0 confirms coverage
  only. The 2026-12-16 run was inconclusive too, for another reason: the Harkonnen campaign chose Arrakeen (Atreides
  base, phases 3 -> 1 -> 2), never Lardah, and logged 0 `wesc` (archive `20261216-045720`; 0 traps, 59,136 rows,
  0 invalid). The `lardah` scenario now pins Harkonnen's foothold capture to Lardah (`campaignTarget`, `muster.py`;
  [TESTBED](docs/TESTBED.md)). Read the log for `bcamp` `act: pin`, then `footcap` at Lardah, then `wesc`; no `pin`
  row means Lardah was missing or ineligible for Harkonnen. Live 2026-12-16 (archive `20261216-080013`, inconclusive
  again): the pin fired (g 790) and Harkonnen's footcap chose Lardah at g 790 / 825 / 1605 / 2110, but switched to
  Sablat in between and Lardah stayed neutral, so no Engage there. Not a clean run: the testbed was built while
  agents had uncommitted rule edits in the tree (strict log checked only 19125 of 67625 rows). Rerun on a clean tree;
  then find why the footcap left Lardah. Diagnosed: no army ever got an order on Lardah. `footcap` `p` is the place
  name and `step` the stepping-stone flag. Harkonnen's Authority starts at 500 (`snap` g 0) although lardah.json sets
  1500, drains to 148-203 by g 1650-1905, and the pin then fails FF_AUTH 150 (g 1635-1745) and the Annex-cost gate
  (Lardah ~195 vs 168-203, g 1750-1905), so the stepping stone Sablat wins. The mustered pack dissolved at g 859-878
  (vanilla Resupply orders). g 855-1590 has no `footcap` row and the log can't say which gate fired. Built offline,
  not yet live (commit 20c903f): `"resourceCaps": {"Authority": 1500}` in lardah.json raises the cap the start
  stock is clamped to, and `bcamp act pinx` names the gate that rejects a live pin. Check `snap` g 0 Authority 1500
  and the `pinx` rows. The other scenarios' Authority / Influence / Manpower / Plascrete starts are still clamped.

For separate steps and event inspection, run these from ai-mod instead.

```powershell
.\mod.cmd verify
.\mod.cmd testbed on --scenario lardah
.\mod.cmd match 10
.\mod.cmd log --strict
.\mod.cmd log --event capconflict --event wrel --event wflee --event weaten --events-jsonl
```

Confirm the match actually exercised a warning during a capture. Require no recovery Move outside Regroup,
no stuck pack, and no competing Pillage by committed members. Inspect each `capconflict` with the order and
army IDs before enforcing ownership. Compare deaths and objective completion with the [recorded cases](validation/worm-exposure.json).

Use `raze`, `mod match 20`, then grade with `.venv\Scripts\python.exe tools\razecheck.py <archive.log>` (one line
per row: pass / fail / no-data, with evidence and what it can't grade). Pass: remove the row. Fail: retain one
evidence-linked issue.

| Check | Pass when |
|---|---|
| One wave objective (`dob`) | Base damage improves on a baseline. One target per pass and no walk at the base passed in 3 raze matches 2026-12-16 (7-26 passes each); Arrakeen lost only 1-5% per 20-min match |
| Field hysteresis | A field target is taken/dropped at most once per minute per member. Flips under 60 s fell 6 -> 3 -> 1 over 3 raze matches 2026-12-16 (`bcamp fdrop` reasons, then the fog grace `BC_FIELD_FOG_T`); the last is a threat-bar drop (164k vs our 910k) then a new 290k army 15 s later (archive `20261216-044441`) |
| Focus fire | Enemy losses improve on a baseline. Concentration passed in 3 raze matches 2026-12-16 (89-92% of 10 s windows on <= 2 targets, 0 traps) |
| Turret guard | Occupation completes while a field army stands beyond BC_GUARD_R, without abandoning the village. No case in 3 raze matches 2026-12-16 (one began as the log ended) |
| Defense Breaches | Damage per second improves during its effect. Casts coincide with the attack, but in 3 raze matches 2026-12-16 (10 casts) the base lost about 0%/min before and after: see Base damage |

## Active validation

- Ten campaign defects are fixed in source and installed: coalition double counting, defense readings from a
  different base, capture target replacement, busy-army launch power, gathering at the village, routing past
  the gathering point, ignored claim refusals, missing live-war gating, repeated column waits and reused
  phase-destination timers. All ten regressions fail before and pass after in both boot files; five control
  cases also pass. The full suite has 57 passing tests; `bcheck` reports zero issues with its baseline unchanged.
  The 20-minute verification match is running. Baseline: 77:33 game time, 124,302 events, strict health pass,
  Arrakeen 100 -> 99% over five attack windows. Evidence: [campaign review](validation/campaign-review.json).
- Fixed in source: minor-raid defense respects live claims on orderless campaign armies; the base Supply Drop
  step-in respects the selected wave objective. Both compiled-bytecode regressions fail before and pass after;
  42 tool tests pass, `bcheck` reports zero issues. Follow-up: 55:08 game time, 73,324 fully parsed events, no
  game exceptions or rule failures. No `dkeep` case or assault window occurred; Altar was taken by Fremen first,
  so capture/raid behavior and base-damage improvement remain unverified. Evidence:
  [campaign-capture-ownership.json](validation/campaign-capture-ownership.json).
- Altar reproduction: `testbed on --scenario altar`, `match 14`, map seed 5705907. Same geography does not guarantee
  identical combat. Check `dkeep` while Harkonnen occupies Altar, capture completion, and idle defenders remaining usable.

## Open issues: campaign and fights

- [ ] Lardah follow-up requires a live match with the new boots. Check capture completion, rejected moves,
  order overlaps and recovery after a synchronized step. [Evidence and seed](validation/lardah-capture.json).
  The 2026-12-16 run never reached Lardah (see `check-lardah` above); the `campaignTarget` pin was added the same
  day (config checks in `tools/test_scenario_config.py`, bcheck 0 issues). A live `check-lardah` run is next.
- [ ] O-waz: the director canceled Harkonnen's liberation at 48:20 after counting about 230k nearby renegade
  raiders that were not targeting Harkonnen (179k reach vs 324k opposition). Check whether neutral-raid threat is
  too conservative before changing shared queries; the follow-up archive is in the capture-ownership record.
- [ ] Base damage remains too low. Diagnose time under the guns, Siege mix, operations and supply before adding
  attack exceptions. Main-base damage mechanics are in REVERSING.
  Diagnosed 2026-12-16 from the raze archives `20261216-034822`, `-041604`, `-044441` (Arrakeen ended at 95-99%):
  the wave almost never targets the base. Direct-raze `dob` was a field army 75% of pass time, the turret village 23%,
  Arrakeen 2.5% (85 s, Smugglers in the second archive, which took 4 of that match's 5%, about 3.1 hp per army-s,
  in line with the unit data). `ArmySiege` on Arrakeen per match: 0, 81, 2; on villages hundreds (Damha sits 70 from
  the base, inside its 80 gun range, so the guns kill the waves besieging it). Go phases fill 18-33% of a match; the
  first army inside 100 arrives 40-235 s into a go or never (5 of 10 goes); Harkonnen never comes within 500.
  Defense Breaches: 4 of 10 casts had no army inside 100 during their 90 g-s effect. Supply, regen and armor wear are
  not limits. Built (offline, 2026-12-16): a base-first latch (raze.py `BC_LATCH_R` 110, map `bclat`). Once a wave
  army of the go (not below LIFE_CRIT) stands within 110 of B, `dob` is B for the rest of the go, above the field army
  and the turret village; one-way, a new go starts unlatched, off while M < BC_KEEP x D. Logs `bcamp latch` (tgt, d,
  army) once per go; `field` / `fdrop` rows carry `ratio` (owner power / ours near B x 100; 30 is the take bar).
  Live 2026-12-16 (raze, archive `20261216-074636`, 0 traps, 0 invalid): one latch (Fremen g 1930, army 102 from
  B); within 20 s the wave's ArmySiege went to Arrakeen, razecheck Base latch passes (6/7 commands on B, 0.86 %/min
  latched vs 0 unlatched), but Arrakeen still ended at 99%. The go ended 70 s after the latch: Fremen M fell 1.55M ->
  1.16M -> 1.0M (D 1.4M) in g 1895-2025 while 6 of 10 armies fought Militia Heavy / Demo near the base.
  Diagnosed over the four raze archives (11 goes; scans `C:\ct\w\wl\`): the wave spends most of a go besieging
  turret villages (Eydalus 168 from B: 190-600 s at 157-166 out; Aegdalus 107; Damha 70), each siege spawns 3-4
  militia squads that pin it at 90-108 from B, outside the 80 gun range. The 074636 latch fired for an army bound
  to Aegdalus, not the base. Goes that went straight at the base did the most damage (3-4%; village goes 0-1%).
  Logged M overstates the wave 2-3x (g 1900: M 1.55M vs 0.59M within 250; Smugglers 500-750 out, Harkonnen 750+), so
  the real arrival is ~0.4-0.7 x D. A higher entry bar can't help: M/D never reached 1.5 in muster nor 2.0 at all.
  Damage is 1.2-3.3 hp per army-s inside 80; the base (40000 hp, no regen) needs ~13,000 army-s. Breaches timing was
  already fine in 074636 (cast 8 s before arrival) but nothing stood inside 80. Built 2026-12-16: the latch fires at
  BC_APPROACH 250 for an army not bound to a village and then skips turret villages for the go (latch row `ot`);
  Breaches waits for a wave army of the go within BC_BREACH_R 250 (opcast `d`); `Mn` (power within BC_M_R 450) is
  logged on `state` / `phase` rows, and BC_M_NEAR (default off) ends the go on it.
  Live 2026-12-16 (raze, archive `20261216-102437`, 107,270 events, 0 traps, 0 invalid): Arrakeen 100 -> 97% (earlier
  raze matches 95-99%: one match is no improvement yet). 4 latches (was 1): Fremen g 1015 / 1660 / 2800 and Smugglers
  g 2805, at d 230-249, all `ot` none. While latched 61-70% of Fremen's commands named the base (Smugglers 17%); base
  loss 0.40 %/min latched vs 0.02 %/min unlatched. razecheck fails Base latch only on its share cutoff (`LATCH_SHARE`).
  Breaches: 1 cast (Fremen g 2830, `d` 142), base loss 0.00 -> 1.41 %/min. `Mn` is 0.35-0.7 x `M` at the phase rows
  (g 820: M 1.42M, Mn 0.58M; Mn 0 at a go start), confirming M overstates the wave. Next: why Fremen's latched waves
  still send a third of their commands elsewhere (`--around` the latch g), then a match with BC_M_NEAR on.
  Not measurable yet: per-army hit time on the base, base life below 1%, units per army.
  Redesign brainstorm (2026-12-16, not built): [BASE-KILL-BRAINSTORM](docs/strategy/BASE-KILL-BRAINSTORM.md). A
  kill needs kit (Breaches + Defense Sabotage + Siege Incentives), mass (15-20 armies inside 80 together) and a
  window (defender's army away); the go gates on none of them. Plans: A kit strike, B anvil, C forward camp; five
  user decisions listed at its end. Measured in `20261216-102437`: Defense Sabotage (`MGearSabotage`) was held in
  127 `ophold` rows and never cast, because its cast sits behind an order phase (casting.py, `ph` >= ENGAGE) and
  the direct raze has no order; Supply Drop was held 167 times, never cast at the base.
  All-on match `20261216-122625` (raze.json `switches`: all five base-kill switches on, Siege Incentives granted to
  the three members; 70 game min, 0 traps, health OK). Worse than the all-off `20261216-102437` on every number:
  base 100 -> 97% in both, but 1 raze pass against 11, and 9.26 armies lost per 1% of base against 4.67. Armies
  inside 80 of B: 0 in 662 of 729 `bcp` rows, peak 5; siege rate 0.39 %/min over 5.2 min. Per piece:
  - Kit strike: 2 rings (Fremen g 960, Harkonnen g 1850), both `kstrike why timeout` after 300-304 s: no member held
    Breaches in time (1 Breaches cast all match, g 2236). Corrected 2026-12-16: the kit wait did not eat the attack
    time; every timeout was the gather gate (ring armies kept out of `rarr`, fixed 24dbfd3), then an unreachable bar
    and a ring on the far side of B (match 141526 below).
  - Defense Sabotage: 2 `opcast why basekill` (Harkonnen g 2152), 0 `opfail`; still 127 `ophold` rows. Supply drop
    at the base: 6 casts (`sdrop cast why basekill`), first at g 1023.
  - Rotation: 3 `rot out` (Smugglers, life 30-39%), all 3 `rot dead` within 11-13 s; no `safe`, `back` or `in`.
    0% survival is under Plan C's 40% bar: walking out of the gun at 40% life is too late. Kills this form of Plan C.
  - `window` rows: 0 (Da never stayed under half its median for 60 s). DR_RETREAT_HOLD: 9 `stay why wraze`.
  One match, all switches together: the overall numbers are the combination; the per-piece rows above are not.
  Built 2026-12-16 from the brainstorm (offline smokes pass on hlboot; first live run above):
  - [ ] Instrumentation, always on: `bcamp bcp` rows (base raw `life`, `n80` armies inside 80, `D` = `Dg` + `Da`),
    `Da` / `Larm` on `state`, `window` rows (Plan B shadow: `Da` under half its running median for 60 s);
    razecheck prints siege rate, armies lost per 1% of base, strike-window seconds. Check the rows in the next
    raze match, then read the first numbers.
  - [ ] `BK_KIT_OPS` (off): Defense Sabotage on the base zone under the Breaches arrival condition; base Supply Drop
    without the `BC_SD_LOW` gate (the `sdrop` see rows: n 0 in 51 of 64, Fremen n 9-13 at 61-98% supply: a design
    gate, not a bug). Live: `opcast`/`opfail` MGearSabotage why basekill; the zone target is unverified.
  - [ ] Kit strike (default; replaces the field-army and turret-village rungs, AI-POLICY "Kit strike"): kit gate on
    Breaches, shared ring 100 from B away from turret villages, B-only objective, go ends on the trade. Not built:
    the striker / screen split. Live: `kring` `kstrike` `kitwait` `kitend` rows, siege rate.
  - [ ] Rotation (default since the fold; verifier doubts it): a wave army under 40% life inside 100 of B walks 130 out
    until 70% or 90 s (`rot` rows). Proven if 60% of exits are `safe` and back `in` within 120 s; else delete
    rotate.py. 130 out is usually enemy land: survival is measured, healing may not happen.
  - [ ] Siege Incentives: its +50% multiplies after armor (Trooper 5 -> 7.5, not 12.5; brainstorm table and kill
    rows corrected: 20 armies with the kit ~88%, not a kill). Vanilla weights it only for Statecraft AIs (rank 24-47
    for the rest). Proposed, not applied (user call: always on, every AI): `development.SupportStructures.aiWeights`
    + `{value: 40}` (rank 2-3 for Military / Economy AIs). Scenario key `grantDevelopments` pre-grants it
    (unverified live).
- [ ] Fight retreat pulls raze wave armies off the base (not starvation; checked 2026-12-16 over the four raze
  archives, scans `C:\ct\w\diag\`): 74 Resupply leaves of 56 in-go armies, 61 right after our own `retreat` row
  (`adj` 0-55 against 16k-740k enemy power), 79% of those with a known supply at 0.5 or more (3 below 0.15), 40 of
  74 within 150 of B, about 25 died within 90 s (034822 g 2980: 4 of 4 gone). Vanilla idle Resupply is held as
  designed (`stay` why raze 87-243 per match). Built: `retreat` rows carry `wave` and `dB`; DR_RETREAT_HOLD
  (default off) holds a wave army within BC_DR_AT of B at a final balance in [0.40, 0.65] (`stay` why wraze).
  Live `20261216-102437`: 52 of 163 `retreat` rows are wave armies (29 retreat, 11 stranded, 8 doomed, 4
  disengage), almost all within 300 of B, but only about 2 retreats fall in the hold's [40, 65] window; the rest
  read `adj` 0-10, a fight already lost. The switch would change about 2 retreats a match. Next: decide whether a
  losing wave fight near the base should be held at all (user policy), not a wider window.
- [ ] Siege order trace (`arm` on order / phase / stop / end, `uleave`, both gated). Live `20261216-102437`: 14,749
  of 14,782 `uleave` rows were vanilla's empty `removeUnits` calls (3.5 MB); `removeUnits` with an empty list no
  longer logs (built, not yet live). 33 real `removeUnit` leaves remain to read. `bcheck --commands` no longer lists
  the removeUnit call sites the trace wraps.
- [ ] bcheck now also builds every off switch on (2026-12-16). Since the test cut, two switch-on paths have no smoke: BC_M_NEAR on, and the Lardah pin scan (it builds only
  with `--scenario lardah`; bcheck covers it statically). DR_RETREAT_HOLD on is smoked. A trap there shows only live; read `trap` rows
  after the first match with a switch on. Offline tests now check breakage only (README "What offline tests may
  check"): 302 tests / 443 s -> 110 tests / 139 s per boot, 2026-12-16.
- [ ] Command conflicts, militia target changes and distant melee targets:
  [INPUT-SPAM-TODO.md](docs/INPUT-SPAM-TODO.md). Stable-ID evidence identifies hero #7729 receiving Move and
  ArmyFight within 0.5 s six times; competing ownership is still a hypothesis.
- [ ] `doomed` can keep far armies fighting to death in a lost base fight. Decide whether the raze balance should
  override it.
- [ ] Consider nearer footholds for members already at the base, improving drop/heal access.
- [x] Dormant order-Raze path removed 2026-12-16. BC_GO_WIN remains.
- [ ] Ring armies pulled away mid-gather by `Resupply(1,1)` and `retreat` doomed/stranded orders (heal/*, orders.py),
  and the defender's hunts on single ring armies. Read the next match's `in80` rows first.
- [ ] Kit strike commit quality (152618 problems 1-3), built 2026-12-16: ring bar 0.4 x the strongest member's M,
  one shared Dg (`bcdg`), phase bars on Da (even-fight fallback on D), ring/nm logged on timeouts, no feed. Live:
  `kstrike` s / why / ring / nm; if every commit is a timeout and damage falls, lower BC_KS_RING_M toward 0.3.

## Older unresolved issues

- [ ] Rally timeout commit sends a strung-out force; conceded village at a near-even 0.9-1.0.
- [ ] Oppression revised (rules/oppress.py, 2026-12-16): 152618's Harkonnen `soln` -48/day follows the casts (246
  casts, 47 rebellions; -10 per Ended stack, -52 per rebelling village, +37 per oppressed village). A cast nets about
  +0.2 production-days against 20 Manpower (trade value 80), so a pick is kept only at production P >= 400
  (`opp_floor`, cdb + OPP_REBEL_DAYS 2) and never on an Office of Order village. Live: `opick` p / pay, `econ` vo / ve,
  rebel armies per match, Harkonnen `soln`. Unverified: production per day; the stack model; the floor may stop
  nearly all casts. Cron Vatia / Feyd oppression bonuses not valued.
- [ ] Liberates win rarely: 8 of 41 over 10 archives (2026-12-15 x8, 2026-10-27 x2; scans `C:\ct\w\lib\`). 21
  never reach Action: Regroup cancel 11 (7 `checkRegroupOrder` jams, median 23 s after launch, all armies alive),
  Waiting refusal 5 (targets 600-890 away, beyond LIB_REACH 450), Engage 5. Of 20 in Action, 7 end in fight retreat
  (median 56 s; `fightb` b0 median 1.2 vs 4.3 for wins, enemy power grows after launch) and 5 in siege lost (3 while
  winning: probably the only besieger died); wins need 209-302 s in Action. Failed targets are retried with no
  cooldown (Gur-nun 10 attempts, 1 win). Open: an army-id trace per Liberate (in progress), then the Regroup jams;
  then a per-target cooldown after a Cancel.
- [ ] Harkonnen army losses: the old "38-54 deaths" doesn't reproduce. 8 normal matches 2026-12-15/16: 2-13
  `odead` per match (52 total; Atreides 88, Fremen 126, Smugglers 42), 44 of 52 while on Resupply after a mission,
  none on Annex / Pillage, launch balance medians 4.8-7.2. Meat grinder is a unit-mix style only. Manpower 5/day is
  the early rate (29/day by min 28); the drain is Oppression (above). Missing: a killer cause and `oid` on `odead`
  (28 of 52 deaths had no army in view).
- [ ] Turreted enemy villages kill far more than measured (cover priced by turret power); warzone vs order balance
  disagree in captures; no reinforcement of a running siege; raid relief underestimated; lone army fights on after
  its hunt ends; harvester hunts inside enemy land.
- [ ] Order balance spikes after the militia dies (enemy 0 -> 138.5M); `fight` me% counts expiring temporaries.
- [ ] Resupply removeUnits rhythm (vanilla, low); CP cap (Command Post, low).

## Coverage still needed

These are carried-forward edge cases, not a claim that none of the associated rules has ever run. Deliberately
trigger a case before changing it; the historical pass criteria are in the archive.

- Late-scenario rules: coalition pressure (BK_SPLIT, two-sided truces), joint attack, task board step 1 (shadow),
  urgent attrition, ETA clamp, Corrino Pyre, hero rebuild + air / drone / artillery styles, modded content.
- Economy: water by wind (`water-rank`), stall ban, goal smoothing, wonder steer, airfield first / travel, faction
  buildings, value model Manpower 12, slot reserve (`tresv`), weak water, Underworld HQ neutral reserve.
- Armies: worn picks, desert chase / trips, disengage stand-down / vs contests, sabotage timing, liberate reach,
  resupply loop, task claims / rally claims, stealth at our village, anti-air counter, busy block, supply block,
  siege memory, far launches after a failed ride, stuck worm plans, untargetable targets, concession reopen, capture
  guard, raid `behind`, Defense gate + doomed stay, forecast migration, rally reach, capture top-up (`drain` hold),
  Patrol `there`, walkable snap.

## Next work

- [ ] User's 8-agent program (2026-12-16). Running: 1 strategic commitment (strat.py / forecast.py: 170 pressure
  objectives abandoned within 11 s, 154 with zero friendly power; Fremen Sha-dud g950-960 in 141526), 2 army
  ownership (competing writers, refused claims, emergency interruptions, one redirect cancelling a group order),
  8 benchmarks (normal-resource and late-game, seeds, rotated factions). Queued until 1, 2 and 8 land:
  3 combat forecast (deliverable power: arrival, health, supply, commitments, interception; one shared forecast for
  launch / continuation / retreat; enemy-village sieges complete 10/64), 4 victory planner (extend bkill.py: our
  fastest route vs opponents' projected wins; accelerate, disrupt economy, deny, intervene; reject plans that miss
  the deadline), 5 objective selection (board.py / value.py / director: gain, success chance, losses, opportunity
  cost, time; simultaneous objectives; arbitration in shadow mode), 6 economic forecast (shortages, recruitment,
  replacement, expansion and operation costs; normal starting resources), 7 LLM steering (goal expiry, stale capture
  candidates, revalidate after latency, defend / pressure / recover / victory goals, progress and outcome feedback).
  Landed (unbuilt until the next check batch; all switches default off, on in fast / raze):
  - 1: the press keep counted only armies with eta <= 60 s and skipped armies on a Military mission > 250 out, the
    pick counted every spare army within PRESS_R 450, so a press read 0 power on its first keep pass (168 of 170 drops
    pre-launch; Sha-dud g950-960 post-launch). PRESS_FORCE (strat.py `_press_force`): the keep counts the order's
    armies plus the pick's spare armies in full. AI-POLICY 5b.
  - Press launch (follow-up of 1 and 2): 0 of 42 presses in 141526 became an order. strat.py only sets press maps;
    raid.py launches pillage presses, with its own force test (RAID_R 400, raid-ready supply) and faction gates
    (gap, Defense order, Annexation gauge, annexwait). PRESS_LAUNCH: one `_launch_ready` test and one `_press_reach`
    for pick, keep and raid. New fields: `strat` drop `rw` (raid's verdict on the pressed village), `raid` start `pr`
    / `pa` (press age = lag). Accept: launches within 30 s of a press; drops by `why` and `rw`. Annex-mode presses
    (vanilla siege via PRESS_W) not traced.
  - 2: tools/ownership_report.py (conflict / ignored / whole / lost / press per faction-minute). 141526: 28 ours/ours
    conflicts, 0 claim breaches (3550 refusals), 104 whole-order cancels (rally 52), 21 emergency-lost missions.
    RALLY_KEEP_GROUP (rally.py): rally leaves multi-army orders alone. Premise broken: `removeUnit` cancels the whole
    order before Action, so RSG_ONE_ARMY and CAP_YIELD only help Military in Action; a one-army extraction is unbuilt
    (INPUT-SPAM-TODO "Army ownership audit"). Accept: whole.rally 0.
  - 8: tools/bench.py + tools/benchmetrics.py, scenarios bench-normal / bench-late / bench-late-adv, matrices pilot
    (12 runs, 4.7 h) / normal (24, 9.4 h) / late (16, 9.8 h) in work/bench (TESTBED Benchmark). Found: a `seed N` macro
    line persists in prefs.sav, so every archive since 2026-10-27 is map 5705907. Fixed: set_prefs / restore_prefs
    keep the seed; fast / raze / vsvanilla now say `seed 5705907` (comparable with the baselines); the check batch
    resets the leaked prefs seed to 0. Next: `bench.py plan pilot --limit 2 --run` (does rotation move bases, snap
    g0 Solari 1000). No victory row exists in logs; elimination detection unverified.
- [ ] Fast testing: [FAST-TESTING](docs/strategy/FAST-TESTING.md) (2026-12-16, research only). x4 gives 3.1-3.9 game
  s per real s, slowing to 2.65-3.0 late; the main thread sits at one core, GPU 19-37%, so more speed alone gains
  little. The console `speed v` has no clamp. Next: a `speed 8` probe and a minimized-window run, then a savestate
  probe at game 10 min, then a 3D-render skip patch (`AppBase.render`) if render cost shows.
  Built 2026-12-16: scenario `speed` and `noRender3d` keys; `mod match` posts keys to the game window (`--fg` is the
  old path). Designs only: savestate start, in-game autopilot. Live `20261216-131648` (scenario `fast` = raze +
  speed 8 + noRender3d, `mod match 13`): 74 game min in 13.5 real min, 5.51 game s per real s against 3.42 for the
  x4 raze `20261216-122625` (1.6x; 6.6 early, 5.2 late), health OK, 0 traps, every key `(post)` with no WARN or
  fallback, the L boost on its game-time trigger. Play kept its shape: kit strike timed out 300 s after each of 3
  rings (2 of 2 at x4), base 100 -> 98% (97%), armies inside 80 mean 1.7 peak 5 (1.5 / 5), focus fire 96% (89%).
  One match each, speed and render skip stacked: not yet split, and not proof of identical play. Use `fast` for
  live checks. Next: split the two levers (fast8 alone), then a savestate start.
- [ ] LLM steering: [LLM-STEERING](docs/strategy/LLM-STEERING.md) (2026-12-16, research only). Step 1: an
  out-of-game sidecar (digest, event queue, ledger, guards) writing capture goals through goalfeed, one steered
  faction, plus a random-edit provider as the noise control; no bytecode change. Gaps found: no hold limit on a
  goal (Smugglers held Eygah 15 game min) and `observedGameS` is never checked. Open: 8 user decisions at its end.
  Built 2026-12-16 (`mod.cmd steer`, TESTBED "Steered match"): providers none / random / claude; dry run over
  `20261216-122625`: 27-44 events and 28-39 would-be calls per faction per game hour, digest ~650 B (max 1.4 KB).
  In game, both default off: GOAL_HOLD_CAP (300 s, `gfx holdend`), GOAL_STALE_CHECK (120 s, `gack` why observed);
  bcheck all-on builds them. Next: a live steered match, `random` arm first, then `claude`.
- [ ] [AI redesign](docs/AI-REDESIGN.md) step 4. Releases verified live 2026-12-16 (Status). Open: a match where
  a vanilla Defense or Patrol pick ties an owned member (claimx held == ask) to see the tie kept, and the remaining
  competing writers (vanilla order-phase commands are untraced). Coordinated escapes and live goal
  steering remain pending.
- [ ] Goals, next slices (AI-REDESIGN step 9). Built: transport (verified live), the capture weight and the
  Authority hold with its shortfall (Status), and (2026-12-16, offline only) the high goal lead: after the Annex
  value's rescore a high goal's target that is a valid candidate (score > 0) is raised to `GOAL_LEAD` 1.01 x the best
  other and fixed as `best` before the scout wait, lone-candidate drop, ring hold and top 3 (`build_goal_lead`, log
  `gfx lead` sc0 / sc); the Authority hold still applies. `test_goals` 36 OK on both boots. Open: see it live
  (`mod goal set Atreides 1018 --priority high`: `gfx lead`, then `ascore` tgt 1018; a normal goal shows `boost`
  only), the lead against the director's pressed village, then the raid / liberate conflicts on a goal target, and
  the `defend`, `pressure`, `recover` verbs.
- [ ] The last 44 `any` log tags (of 1818 fields; 277 before 2026-12-16): entity lists (`armies`, `ents`, `cand`),
  the `dact` hook's `a0`-`a3` arguments and a few Dyn values with no static type. Tag them only where a reader needs it.
- [ ] Other vanilla callers are not traced: the `dact` hook covers only `unitMicroManagement`. If a worm death or a
  command conflict points at an order phase's Move, add a per-caller `doAction` trace (`PER_CALLER`, like `stop`).
- [ ] Refactor, remaining review steps (each needs one raze match, they change emitted layout): the three target
  pickers as one scan (the field picker's double walk merged); the raze loop as classify-then-dispatch; micro.py one
  wrapper per site; `build_retreat` (heal/retreat.py) as stage emitters; strike / route / opsbrain cleanups; then per-go
  records for the campaign state.
- [ ] Read `trap` rows after every match (`grep "e : trap" game.log`): each is a rule pass aborted by an
  exception. The 01:07 `wormtest` match (6 min, after the as_a fixes) had none.
- [ ] Task-board activation is on hold (`BOARD_LIVE = ()`). Shadow data from 14 matches (2026-10-27 to 2026-12-16)
  says the gate would cost captures: of 63 would-yield launches, the yielding siege ended Success in 40 (86%, against
  77% for all 686 sieges) and was cancelled in only 6, and in 31 the faction took the winner's target too. The yield
  picks no losers and frees no armies a winner lacked. Before any switch: a value term the yield can win on (an army
  shortage, a deadline) and a shadow match where yields precede failed launches.
- [ ] Operation reactions and DLC coverage ([docs/OPERATIONS-IMPL.md](docs/OPERATIONS-IMPL.md)); verify remaining
  base-kill operation timing and loadout purchase failures before changing agent assignment.
- [ ] Veteran Militia / Border Defense research under pressure; Supply Drop weight for Vernius; force peace for a
  besieged main base; contact tension step 3; threat weighting (BUSY_W, ETA); strategic director; intel memory;
  peace gate part 2; en-route re-evaluation; objectives over chasing.
- [ ] Strategy candidates from expert play: [docs/strategy/CANDIDATES.md](docs/strategy/CANDIDATES.md).

## Ruled-out approaches and constraints

- Launch patched games through Steam. Direct `D4X.exe` runs can report JIT failures even for working builds.
- Keep every emitted function's register frame under `bcheck.FRAME_BUDGET` (128 KB): the inline trap handlers grew
  one to 528 KB and the game quit at the first AI frame. `bcheck` and `test_frames` enforce it.
- Use `AIEntityGroup` for ArmyFight and live order scans instead of `Unit.aiOrder`. Read contest state from the
  structure's siege component. Smuggler HQs in hostile zones do not count as home.
- Temporary armies leaving lost fights are deliberate vanilla behavior and remain unchanged by user choice.
- Do not revive data-only storm avoidance or power-loss cancel constants that no code reads. Console `report`
  is a static audit; shipped AI logging is stripped; release quickStart is disabled.
- A main base permits only one faction's siege. The lead/supporter Raze-order design was replaced by direct
  commands; members muster on their own land because waiting in enemy land drains supply.
- The retreat latch does not resolve per-army role changes. Historical raw micro-call percentages cannot be
  compared directly with change-only observations.
- Older investigations found no Smuggler micro-None anomaly, unbounded map leak, harvester re-entry into a hot field,
  or missing special-village reach. Evidence stays in the frozen archive; do not reopen without new evidence.
