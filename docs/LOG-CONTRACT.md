# Log contract

The build declares every AIMOD row it can write, and the reader checks every row against that declaration.
A log mistake fails the build, not a strict check after a match.
Code: `tools/logschema.py`; test: `tools/test_log_schema.py`.

## Why

A field named `e`, `t` or `g` overwrote the row's own keys silently (`build_log` stamps `t` and `g`; `e` is the kind), and
the reader checked only a few kinds. The wire format (`Std.string` of a dynamic object) stays: changing it would
leave every archive unreadable for no measured gain.

## Rules

1. Every row goes through one declaration point, `logschema.declare`, at build time.
   - Rule rows use `common._log_ev`. The whole row is written or none of it is, so the variant is exact.
   - Hook rows (`inject.wrapper`, `trace_wrapper`, recorded through `inject.put`) set fields one by one inside traps.
     A row can lack a field whose value threw. Their declared fields are the most a row can have (a subset match).
2. `e`, `t` and `g` belong to the writer. A field with one of these names, a repeated field or a kind that is not
   an identifier raises `ValueError` and fails the build, naming the emitting `file.py:line`.
   `t` is real app seconds (`$Const.get_appTime`), `g` is game seconds (`state.time`; the game runs several times faster than `t`): time every rule's windows and rates in `g`.
3. A kind can be written from several sites. For example, `dmz` has `act : war` and `act : on`, and `dact` is both a
   hook row and a rule row. Each distinct field set is one variant. Exactness belongs to the variant. A row must fit
   at least one variant.
4. Each declared field has a tag: `str`, `int`, `num`, `bool`, `ent` (the entity describer's object), `list` or
   `any`. The tag comes from the HL register type, so `any` marks a dynamic value, such as an id, a reason code or an
   order type. An enum is `str`: it prints as its constructor's name. `logschema.KEY_TAGS` types a key whose value
   is always the same kind even through a dynamic register: `f` (`str`, faction kind), `tf` (`str`, campaign target base owner or `-`), `aid` (`int`, order-linked forecast attempt id), `cid` (`int`, campaign generation id), `did` (`int`, v4 command decision id). A value read with
   `FB.get` (a `Reflect.field` path, so a Dyn register) takes the type its path declares when every class on the path
   declares the field and the type is a number, a bool, an enum or a String (`logschema.reg_tag`; an f64 there is
   `num`). A value boxed with `FB.dyn` takes the type of the register it boxed, under the same rule. An entity read that way stays `any`. `null` fits every tag. `aireport` reads every number as a float, so
   `int` accepts integral floats. The game logs f64 values as ints.
5. `inject.apply` returns the schema in the build report. `mod.py` stores it with each installed boot in the state
   file. `mod.cmd log` archives it in the log's `.meta.json` (`installed_boots`). `logarchive.log_schema` returns it
   only when the archive is verified, the installed build matched the tools (the source map's rule) and both boots
   carry the same schema. `logdata.prepare` checks each row against it. An unknown kind, a missing field (exact
   variants), an unexpected field or a wrong tag is a validation error that names the kind and the emitting source.
   In `--strict` it exits 2.
6. Archives without a schema (logs before 2026-12-15, boots installed before the schema existed) keep the old 16-kind checks.

## Checks

- `test_log_schema.py` reuses the shared test build (`Probe.shared()`, so no extra build).
  - The number of declarations equals the number of `build_log` Call ops in the built code.
  - For every declared variant, it renders a row in the game's format, parses it with `aireport` and validates it.
  - A reserved key, a repeated key, an undeclared kind, a missing field, an extra field, a wrong tag and an
    overwritten kind each fail. A hook row that lacks one field passes.
- A log checked offline needs a build with the match's scenario config (without `wormTest`, the `wtest` rows are unknown kinds).

## Machine-read contracts

### Orders and hunts

- The `order` hook logs after `addOrder` returns. An explicit `oid : null` means the call
  returned no order. Keep the attempt in raw counts. Exclude it from launched missions,
  responses, reissues and order ID coverage. Older logs can omit the field altogether.
- During one game tick a cancellation can log `end`, then `stop`, then the original
  `order`. For the same session, faction and numeric ID, `logdata.order_timeline` replays
  creation, phases, stop and end in that order. The first stop and end count once each
  if cleanup repeats them that tick. Exports and raw timelines keep file order.
- In `rally act=rally`, `n` counts newly accepted dispatches. `kept` counts existing
  walks, Patrols and Resupply trips to the point. `blocked` counts attempts that
  failed a route check or ended without an accepted move. A Patrol refusal followed
  by a successful walk counts once in `n`. These counts cover the logged pass only.
  Older rows omit `kept` and `blocked`.
- For `hunt act=start`, `ok=false` is a refusal. On a successful start, `Ms` is the
  selected power and `M` is the available pool, which can include friendly cover.
  The detailed report shows `Ms / H` when known. It labels the pool separately when
  older rows lack `Ms`. The logged `gate` is a power threshold with contest exceptions.
  `decisive=true` marks a visible enemy Annex worth enough to win on completion.
  `gap=true` marks a response attempted during the normal hunt cooldown. Both fields
  are absent from older logs.

### Fight balance rows (`tools/inject.py` `_balance_before` -> `tools/aireport.py`)

`fightb` (`getOrderPowerBalance`: order fields + `b`) and `fpw` (`HPowerScore.compute`: `b`, `my`, `en`, written right before its `fightb`). Both rows write together or not at all, throttled to one pair per order per `FIGHT_ROW_GAP` (2 game s; first evaluation always writes). `aireport` reads the first and last sample of an order's fight (so the last can lag by up to `FIGHT_ROW_GAP`) and pairs `fpw` with `fightb` only when `b` matches.

### Match end rows (`rules/winend.py`, `rules/elim.py` -> `tools/winrow.py`, `tools/matchoutcome.py`)

- `win` (once per match, exact): `v` (`EndReason`: `Hegemony`/`Political`/`Economy`/`Supremacy`/`ConcededSupremacy`), `f` (winner faction), `blk` (`1` = testbed blocked victory, game continues; `0` = real match end). Hooks victory-test availability calls (`State.checkVictoryConditions`, second check of `ChoamMarket.checkVictory`) and `State.winPlayer`; other `isVictoryAvailable` readers (AI route masks) stay unchanged. `winrow.py` ends `mod match` on the first `win`.
- `elim` (once/player, exact): `f`, `v` (`LossReason`: `Destroyed`/`Assassinated`/`Forfeited`/`DestroyedNeutral`/`Dominated`/`Governed`/`Economy`/`Objective`) at `State.losePlayer__impl`.
- `outro` (once/loss, exact): `f` whose lose-outro `ResultScreen` was skipped to avoid `get_partialPause` freezing game time.
- Classification (`matchoutcome.py` `classify`): `blk=0` + known `f` = verified `win` (reward `1` to `f`, `0` to rivals); `blk=1` = `milestone` (review cut at row, no reward, only first crossing logged); otherwise `censored` (`timeout`/`missing_hook`/`truncated`/`unknown_winner`/`unknown_stop`). Engine-enabled routes come from launch metadata (`engine_routes`), not `vplan.en` (which treats "none enabled" as all three).

### Archive metadata (`tools/logarchive.py`)

`.meta.json` (format 3, bound by `metadata_sha256`) stores `installed_boots` (with each boot's log schema), `crumbs`, `memory`, `health` (`mod log` HEALTH line), and `launch` (`status`: `bound` | `bound_launch_only` | `unknown` + `why`; `at`, `scenario`, `scenario_sha256`, `git`, `pack`, `boot_sha256`, `goals_sha256_at_launch`, `setup` [factions, slot, seed, controls, difficulty, blocked/enabled victories, fog, speed, levers, unknown], `match` [minutes, time cap, `stop` `win|time|frozen|crash|unreached|error`, `end`, `driver_log`, end goals hash]). Pre-format-3 archives stay `unknown` and are never backfilled.

### Army composition (`rules/doctrine.py`, `rules/doctrine_air.py`)

- `dstyle.st` indexes the faction's [styles](strategy/DOCTRINE.md) from zero.
  `dmode.m` is 0 for Field, 1 for Siege and 2 for Hold.
- `dpick.col` is 0 for Early, 1 for Late, 2 for Siege and 3 for Hold. `top` is
  the highest scoring candidate. `air` records a recent air threat, including
  during Siege when it leaves the mix unchanged.
- `dcounter k=air` reports visible hostile aircraft (`n`) and total visible hostile
  combat armies (`of`) when a new alert starts. `gear` records the unit kind (`u`),
  item (`gr`), slot and engine result (`r`).

### Research and construction joins (`rules/research/`, `rules/econ.py` -> `tools/econjoin.py`)

- `rdec` (sparse per-pick attribution, read by `econjoin.py` `decisions`/`first_use`): `seq` (per-faction int), `f`, `w_next`/`w_goal`/`w_own` (`campaign`/`grow`/`passive`/`defend`/`cap`/`choam`/`-`), `alt_next`/`alt_own`, `ev`, `eta` & `use` (days ×100, 0 none), `dlsrc` (`none`/`real_eta`/`siege`/`council`/`tax`/`spec_cap`), `why` (`pick`/`keep`/`fallback`/`have`/`late`/`nospeed`/`tree`/`none`). Joined to `rdev` (`start`/`done`/`cut`) and consumers (`pstart`, `sdone`, `uhqtry`, `bdone`, `gear`, `bcamp`, `chbuy`, `order`).
- Construction (`econjoin.py` `build`): joins `bstart` -> `bdone` on `(s, k)` with `esteer`, `wrank`, `bres`, `bstall`, `rdem`, and surrounding `snap` net rates.
- `esteer why=office` marks an Office of Order rejected for low Manpower or Water income.
- `raid act=skip why=pilllock` protects the next Annex despite a waived pillage surcharge.
  `au` is spendable Authority, `c` the current cost and `d` whole days to fund it.
  On `raid act=start`, `fz` gives the expected new Fear stack and `fd` the funding delay
  for that target. Both are zero for unrelated raids and rejected orders.

### Village assault decisions

Join `chain` to the completed order by `f` and `oid`. It records the successful
village action `sa` and number `n` of healthy survivors before checking their
post-occupation supply. On `raid act=start`, `chain=true` identifies an extra
pass restricted to recent winners. Check `ok` for acceptance. A regular start
can also reuse these troops. On `alift`, the optional entity `chain` is the
funded nearby candidate that woke Annexation. The resulting order can target
another village.

- **`chainnext`** links each healthy survivor's completed village order (`prev`)
  to its first new order (`oid`) observed in the next 30 game seconds. The
  `addOrder` hook reads the returned order's roster, so rejected calls cannot
  consume the link. Match by `f` and `a.id`. Read `type`, `sa` and `tgt` to
  distinguish another siege from a return to base or a diversion. `hp` is a
  percentage, `sup` and `max` are supply points at assignment, and `inside` means
  the order came within the 12-second window. A missing row can mean the army
  died, stayed idle, or received a direct command. Check the new order's
  `end` row for completion.
- **`chainscan`** records one result per extra scan, including refusals hidden by
  the usual raid throttle. `prev` is the latest success that opened the faction's
  window. Simultaneous victories can contribute armies from different orders.
  Use `chainnext.prev` for individual attribution. Both events give elapsed game
  seconds in `dt`, rounded down. `nc` counts combined candidates before filtering,
  or is -1 when the scan stopped before listing them.

  | `why` | What happened |
  | --- | --- |
  | `defend`, `dfn`, `noStructures` | Home threat at `tgt`, active Defense with troops, or unavailable structure list. |
  | `annexwait`, `gauge`, `annex` | Waiting for annexation troops, deferring to a nearly full gauge, or handing `tgt` to the Annex planner. |
  | `unlisted`, `filtered` | Empty list, or no village reached the army check. |
  | `range`, `condition`, `noPick` | No recent survivor in range, none passed life and supply floors, or a later filter left no ranked target. |
  | `ready`, `weak`, `home` | No eligible ground occupier, insufficient strength, or home risk. For a refused candidate, `tgt` is the nearest refusal and `arw` the first unit exclusion if available. |
  | `empty`, `sq`, `air`, `sync`, `fc`, `board` | Empty pick, militia check, no ground unit, waiting for allies, failed forecast, or higher priority task. |
  | `start`, `rejected` | The engine accepted or rejected the raid order for `tgt`. |

`bcamp act=footraid` records a faction releasing its capture target after seeing a
factionless occupation there. A press dropped for the same reason logs `strat act=drop why=raiders`.

`bcamp act=kroute` samples the proposed route from staging to the assembly zone.
Of the first eight intermediate hops (`nh`), `nb` exceed the column's power `pw`
and `nw` have worm activity. The highest defense estimate is `hmax` at structure
`v` in the zone centered on `hx,hy`. Check individual `rhop` rows for actual waypoints.
An army may start elsewhere or fall back to the plain route for supply.

The two `bcamp` rows below are snapshots. Join them by faction `f`, village `tgt.id`,
plan `vd` and game time `g`. Each faction logs at most one sample per village per
30 game seconds for each value of `advance` or `go`. Count these as samples, not orders.

- **`act=pack`** explains the group decision for reinforcements facing a positive
  enemy threat `H`. Individual units can still have exceptions. `local` is our power
  in the arrival ring and `ready` includes that power plus eligible reinforcements.
  `enroute` is the part of `ready` moving into siege range from beyond both the gathering
  area and direct siege radius. The estimate uses the unit's speed and straight-line
  distance to the arrival ring. Older logs omit this field.
  `seen` is visible outside support fighting the village owner. `posted` is validated
  coalition support, or `-1` when the AI skipped that lookup. `tested` and `need` are
  the two sides of the actual comparison, rounded down for logging. For the `ready`
  and `short` checks, a recent retreat raises `need` from `H` to 120% of `H`.

  | `why` | `advance` | Decision |
  | --- | --- | --- |
  | `forced` | false | A forced retreat overrides the comparison. Both `tested` and `need` are `-1`. |
  | `local` | true | `local + seen` already covers `H`. |
  | `ready` | true | `ready + max(seen, posted)` meets `need`. |
  | `short` | false | The same force falls short of `need`. |

- **`act=vspost`** records the strength a faction reports to its coalition, including
  zero reports. `narr` and `arr` give unit count and power credited as arrived.
  Before launch this covers the 120-unit ring. During an advance or escort
  (`go=true`) it also covers available reinforcements within 300 units. `nsent`
  and `sent` cover farther units expected within 45 seconds. `held` counts units
  explicitly withheld for regrouping, a rejected command, another strike or a worm
  delay. It excludes other eligibility failures, so the counts need not sum to army size.

### Cross-cutting linkage

- **Plan id (`did`/`vd`):** `vdec` stamps `did` (game s decision began, stored in `vdid`). `vplan` and `bkill act=level` carry `did`; `pdec`, `cnact act=vote`, `chbuy`, trade rows, `bcamp`, `raid`, `strat`, `bkpress` carry `vd` (`0` none). Hook `order` rows are unstamped (`inject.py` has no rules builder); join on `f` and latest `vdec`/`vplan` at or before `g`.
- **Strike timing.** In `vdec`, `vtrn` and `vplan`, `res=arrival` means the planner chose village disruption because the next unlaunched base strike would arrive after the Hegemony deadline. Compare the estimated landing day offset `kl` with `elr` in `vplan`. The decision uses unrounded values.
- **Forecast attempt (`aid`/`cid`):** gate 1d (`rules/siege.py`) assigns monotonic `aid` (maps `fcseq`/`fcpend`/`fcord`/`fcsao`/`fcsdo`/`fcsab`; legacy `sfo`/`sft` maps removed) through `sfc`/`sfca` -> `join` -> `inject.py` `_order_before`/`_order_after` -> `order`, `sact`, `sdmg`, `sfire` (absent forecasts are `null`, never `0`; pre-§2 logs without `lk`/`oid` are `unverified (place-only)`). Main-base rows add `cid`/`cg` (campaign gen `bcgn`).
- **Diplomacy reconstruction:** Engine hooks run in call order at one `g` (`ForcePeace` logs `dans` before `dsend`; `declareWar` logs `dtend`/`dstat` before `dwar`). States: **sent** = `dsend r=1`; **settled** = `dans act=confirm r=1` (`dtrt` precedes `dans`); **refused/expired** = `dans act=refuse` with `exp=0`/`1`; **uncertain** = `dsend r=1` with no `dans` for `(pair, ot)` past `getTradeDuration`. `dstat st1=War` without a same-second `dwar` = **unrouted war** (treason/effect). `dtrt` without `dans confirm` = council resolution (`cnr`). Unobserved: pre-`offercap` amounts, per-transfer stocks, human UI drafts, Spice-contract vs upkeep refusal split when `sw >= rw`.

## Row glossary

`tools/logschema.py` is the authoritative build-time schema for exact field names, variants, and types. These tables document emitters, offline readers, and non-obvious semantics, units, and codes.

Conventions: `r` = `EReason` index (`tools/ereason.json`, `1` = `Success`); `%`-suffixed fields = value ×100; `bp` = basis points (×10000); `vd` = standing `vdec.did` (`0` none); **observer only** = no gameplay rule reads the row or its maps.

### Core & Match Lifecycle

| Kind | Emitter | Reader(s) | Semantics & Non-Obvious Fields |
|---|---|---|---|
| `win`, `elim`, `outro` | `rules/winend.py`, `rules/elim.py` | `winrow.py`, `matchoutcome.py`, `pilotcheck.py`, `combatreview.py` | Victory/milestone (`blk` 0/1), elimination (`v` LossReason), skipped lose-outro screen. See Match end rows above. |
| `cost` | `rules/cost.py` | `logfeedback.py` | Whole-match 60 s timing (no `f`): `k`, `a=[{s, us, n}]`. Nested slots do not sum; off under `COST_LOG: false`. |
| `snap` | `tools/inject.py` | `aireport.py`, `benchmetrics.py`, `scorecard.py`, `econjoin.py`, `pilotcheck.py`, `revcompare.py`, `steer/*` | 30 s per-AI snapshot: stocks (`sol`/`au`/`inf`/`mp`/`pc`/`kn`), net rates (`soln`/`aup`), `cp`/`cpf`, `armies`, `structs`. |
| `econ` | `rules/efc.py` | `scorecard.py`, `econjoin.py`, `livecheck` | 30 s forecast (`*n` net/d, `d*` days cover; **99 is a cap** — read `*n`). `sres` = vanilla reserved Solari, `sfr = sol - sres`, `dsolf`. Uncommitted spends omitted. |
| `order`, `phase`, `stop`, `end` | `tools/inject.py` | `aireport.py`, `logdata.py`, `logfeedback.py`, `scorecard.py`, `benchmetrics.py`, `combatreview.py`, `strategypairs.py`, `strategypush.py`, `ownership_report.py`, `revcompare.py` | Order lifecycle. Military sieges (`sa` set) add `arm` (≤24 `id/dist/b` entries separated by `\|`; `dist=-1` none, `b`/`-` in `besiegers`). `order` adds optional `aid`; `stop` adds `src` and optional `rc` (`sinc`/`disengage`/`trespass`). |
| `uleave`, `dact`, `dstop` | `tools/inject.py`, `rules/commands.py`, `rules/orders.py` | `logdata.py`, `logfeedback.py`, `combatreview.py`, `ownership_report.py`, `strategypush.py`, `razecheck.py` | `uleave`: pre-removal on siege `removeUnit`/`removeUnits` (`arm`). `dact`: unit commands (`result` `EReason`; rule `_do_on` sets `why=treason`, `result=Invalid`). `dstop`: rule `removeUnit`/`stop` (`src`, `k`). |
| `micro`, `fight`, `pick`, `pw`, `aw`, `call` | `tools/inject.py`, `tools/aware.py` | `aireport.py`, `logdata.py`, `logfeedback.py`, `benchmetrics.py`, `scorecard.py`, `pilotcheck.py` | Engine hooks: `micro` (`mode=changes`), `fight`, `pick`/`pw`, `aw` (10 s threat scan; flags `sand`/`vis`/`mv`/`ls`/`hz`), `call` (`ailog.json` traces e.g. `Console.runCommand`, `set_isAI`). |
| `fightb`, `fpw` | `tools/inject.py` | `aireport.py` | Live order power balance paired by `b`, gap `FIGHT_ROW_GAP` (2 s). See Fight balance rows above. |
| `odead` | `tools/inject.py` | `aireport.py`, `logdata.py`, `scorecard.py`, `benchmetrics.py`, `combatreview.py`, `razecheck.py`, `revcompare.py` | Dead army removed from order: `hp=0`, `lr` (last fight life ×100, `-100` unsampled), `kl` (first `combatInfos` opponent), `db` (base dist; `1073741824` none). |
| `sown`, `sdone`, `edmg`, `edead`, `bdead`, `occ` | `rules/combatobs.py` | `logdata.py`, `combatreview.py`, `econjoin.py` | CF-2 observers (maps `cdmg`/`bsnap`/`cocc`; cost `obs.sown`..`obs.occ`). `sown` (`o0`/`o1` null=neutral, `src`, `ab`); `sdone` (`f` null=raid, `rk`, `sa`); `edmg` (non-zero damage per `(v,src)`, flushed on `death`/`idle`/`window`); `edead` (`cause`, `kl`, `asst`, `tdmg`, `lasts`); `bdead` (`die`/`destroy`, `uid` `-1` unknown, `psid`); `occ` (transitions + 10 s `hb`, `pr%` `-100` none, `occ`/`con` ≤16 ids). |
| `open` | `rules/openobs.py` | `logdata.py`, `combatreview.py` | CF-4 pre-selector observer (own sight + public info; `trg` `init`/`chg`/`end`/`hb` 2 s/10 s/60 s; cost `obs.open`/`obs.open.skip`): `seq`, `n`/`np`/`nr`/`nc`, `a` (≤12), `tgts` (≤4 within `OPEN_REACH` 480: `cls`, `en`/`mil`/`tur`, `vh`, `role`). |

### Military & Campaign

| Kind | Emitter | Reader(s) | Semantics & Non-Obvious Fields |
|---|---|---|---|
| `tpick` | `rules/board.py` (`_portfolio`) | `revcompare.py` | Task board arbitration (log-only, 20 s/target): rule pick `k`/`tgt`/`sc` (`gain/(T+30)`) vs board best `top`/`topk`/`topsc`; `F` unclaimed value `< SIEGE_P`, `U` value for `n` higher entries, `inb` (`U + launch <= F`). |
| `sfc`, `sfca` | `rules/siege.py` (gate 1d) | `combatreview.py` | Enemy-village forecast (`sfc` 10 s; throttled evals emit `sfca`): `aid`, `win` (s), `pass`, `fc%`/`bar`, `theirs = ta + tc + tm - pj`, `pc` (1=Peace/Tribute), `fl` unseen owner floor, `thp` raw threat, `n` idle pool (`-1` unpooled). Refusal logs `space why=fc`. |
| `join`, `sact`, `sdmg`, `sfire` | `rules/join.py`, `rules/sdiag.py` | `combatreview.py`, `scorecard.py` | Linked by `oid`, nullable `aid`/`cid`. `join`: `win` (`siege_window` owned / `90` neutral). `sact` (first Action): `lk`, live `H`/`M` vs forecast `fo`/`ft`, `nsel`/`sel`/`apw`/`nmiss`/`miss`. `sdmg`: `dt` to first damage (`tgt`/`atk`). `sfire` (5 s): `pr`, `od`, `mb`, `cv`. |
| `tcan`, `ocan` | `rules/orders.py` | `strategypush.py` | Pre-cancel diagnostics for `<none>` Military cancels. `tcan` (`checkOrderTerminations`): `w` site (`1` Shuttle, `3` no units, `5` Peace, `6` `!cba`, `7` besieged). `ocan` (`addOrder` unit-steal): `by` (`-1` none), `bt` (`2`=Defense), `sh` shared units (cancel skipped when `n >= KEEP_MIN` and `sh <= n / KEEP_SHARE`). |
| `cfire` | `rules/cfire.py` | `livecheck` | Siege blocked by `TCeaseFire` (`tcan w=6` or foothold): `src` (`order`/`camp`), `left` (s, `90` unknown), `choice` (`wait` skip / `drop` cancel), `pr%`/`walk` (Action), `why` (`short`/`long` pre-Action; `gauge`/`pivot`/`noalt` Action). |
| `wfail`, `sengref`, `sengcut` | `rules/ride.py`, `rules/join.py` | `strategypush.py` (`wfail`) | `wfail`: siege walk-plan failure (`min%`, `far`, `sup`, `ld`; join Waiting `end` on `oid`). `sengref` (15 s): Regroup hold (`M` vs `need`). `sengcut`: owned-village Regroup cancelled (`M < SIEGE_KEEP_BAR * H`). |
| `apay`, `ares`, `astall`, `apower`, `areach`, `agap`, `alift`, `nlarm` | `rules/tasks.py`, `rules/annex/` | `logdata.py` (`nlarm`) | Annex & capture diagnostics. `apay`: action paid (`why` `paid`/`retreat`/`drain`, `pr` ×100, `ref` refundable `sunkCost`). `ares.au`: spendable Authority at prio 3. `astall`: stalled occupation (`price`/`idle` >= `ASTALL_T`). `apower`/`areach`: weak/unreachable drops (`pa` Peaceful Annexation reason). `agap`: ≥90 s scan gap. `alift`: gauge re-armed after `MissingResources`. `nlarm` (20 s): unit counts by order (`ms`/`mf`/`df`/`rs`/`pt`/`dc`/`ot`) + `ar`/`lo`/`su`/`fr`/`id` (`sidle`). |
| `pstart`, `pannex`, `jwait` | `rules/pannex.py`, `rules/siege.py`, `rules/join.py` | `aireport.py`, `combatreview.py`, `econjoin.py` | `pstart`: vanilla Peaceful Annexation (`cost`/`ic` deducted, `days`). `pannex`: fallback Peaceful Annexation (`for` gauge pick or null). `jwait`: leader-village launch waited `dly` s for partner sync. |
| `dkeep2`, `dspare`, `dquiet`, `defdiv`, `retreat` | `rules/defkeep.py`, `rules/heal/*` | `revcompare.py` (`retreat`) | Defense & retreat. `dkeep2`: skipped premature `Success` stop on besieged base. `dspare`: kept `n` pre-Action siege armies out of Defense. `dquiet`: emptied idle main-base Defense. `defdiv`: Defense vs marching Annex (`keep`/`detach`/`recall`). `retreat`: `act=neutral` populates `nn`/`nid`/`nbx`/`nby`/`nbp`/`nsx`/`nsy`/`nsd`/`nfo` (`1`=fighting us); others `0`. |
| `wcut`, `wflee`, `wfree`, `wtest`, `weaten` | `rules/worm.py`, `rules/wormtest.py`, `tools/inject.py` | `aireport.py`, `logdata.py`, `logfeedback.py`, `benchmetrics.py` | Worm safety. `wcut`: Action siege remnant cut (`b < WORM_CUT_B`, never base or `pr > 0`). `wflee`: `peer=true` order trigger, `w` worm dist, `d` move dist. `wfree`: command bypassed `aimod_wormonly` within `WORM_HOLD` s. `wtest`: forced spawn. `weaten`: worm kill (`o` null=neutral). |
| `opz`, `optest` | `rules/opzone.py`, `rules/optest.py` | `mod.py` (`check-opzone`) | `opz` (2 s/faction; `go`/`fail` always, else 6 s): `TToxicVapors_Armies`/`OrbitalStrike` escape: `left` (`90` default), `hp`, `rpm`, `eta` (`-1` none, `-2` unsampled, `1048576` frozen), `gain`, `ex`/`d`, `ch` (`go`/`fail`/`stay`/`siege`/`wait`/`nodest`/`rot`/`worm`/`strike`/`camp`). `optest`: `opTest` cast (`ok` 1/0). |
| `rot` | `rules/rotate.py`, `rules/micro.py` | observer only | Base-kill rotation (`age` s since `out`, `hp - hp0` regained): `out` (<40% hp inside `ROT_R` 100), `safe` (>100), `back` (`life` ≥70% / `cap` 150 s), `in` (<100), `end` (alive outside), `dead` (`ph` 0=exiting / 1=out / 2=released), `hold` (`k` skipped micro, 10 s). |
| `bcamp` | `rules/bkcamp/*` | `logdata.py`, `logfeedback.py`, `scorecard.py`, `combatreview.py`, `bkreach.py`, `razecheck.py`, `econjoin.py` | Campaign acts (all carry `vd`, `tf`; `hp` = base % except `skip` = army hp/su; `bcp` = raw `life`/`lifemax`): `pin`/`pinx`, `footx` (`why` 1/3/4/5, gross `au`, spendable `sv`, `v2=1`), `footlost` (current claim released after losing both siege and occupation to the same owner), `footcap` (`tp`, `rch`, `tu`, `jc` arrived+dispatched), `footalt` (`sa`, `ok`, `r`), `footsg` (`su`/`sm` vs `via`), `mskip`, `cmode`, `press`, `vstrike`/`vswait`/`vsrel` (`why` `base`/`owner`/`target`/`nopartner`/`stall`/`timeout`/`due`), `nrel`/`nowar`, `nogo`/`approach`/`take`/`skip`/`kstrike` (`near`/`pk`/`ring`/`nm`)/`kitwait`/`kitend`/`wave` (`measures.waves`), `raze`/`direct` (`cg`=`bcgn`), `pmx` (`busy+gate+life+nostg = p-pm`, `sh` in `pm`, `br`/`bh`/`bm`/`bo`/`brk`/`bd`/`bi`). |
| `mflux`, `rhop` | `rules/bkcamp/numbers.py`, `rules/travel.py` | observer only | `mflux`: `M`/`Pm` transitions (`a`/`from`/`to` ≤12 + `more`; `0` unseen, `1` M+Pm, `2` Pm, `3` short supply, `4` `gfar`, `5` low life, `6` no staging, `7` Resupply, `8` heal, `9` Military, `10` other, `11` press, `12` Resupply-in-Pm `brk`, `13` Defense `bd`, `14` Discovery `bi`). `rhop` (20 s): hop worm activity `aact`/`hact`/`mact` ×100 (`hact>0` desert fallback, `md` 3rd-zone cut). |
| `raid`, `strat`, `bkpress`, `bklv`, `strike`, `sgnear`, `dtru` | `rules/raid.py`, `strat.py`, `joint.py`, `annex/scoring.py`, `bkstate.py`, `army.py`, `commands.py` | `aireport.py`, `scorecard.py`, `ownership_report.py`, `combatreview.py`, `revcompare.py` | `raid`: `refuse why=ready` (`H/C/Mi/M=0` untested), `skip` (`race`/`rcamp`/`annex`/`foot`), `start` (`pr`/`pa`/`aa`/`an`/`ak`), `abort`/`split`/`keep` (`weak` `H=fc%`, `M=ABORT%`; `annex` `H=au`). `strat`: `vd`, `jp`, `drop` `rw`/`why=vs`. `bkpress`: `jn`/`jp`, `reach`, `ar`/`ay`/`as`/`am`. `bklv`: stepping-stone Annex (`r` vs `w`). `strike`: `camp` adds `Mc`. `sgnear`: near-base threat `th`. `dtru`: truce partner dropped (`defense`/`defworm`/`action`/`micro`/`doact`/`orderend`/`order`). |
| `vheg`, `vdec`, `vplan`, `bthreat`, `bkill` | `rules/hegfinish.py`, `rules/victory.py`, `rules/bkill.py` | `strategyreview.py`, `scorecard.py`, `matchoutcome.py`, `steer/*`, `revcompare.py` | `vheg` (60 s; skipped if Hegemony off): `p%`, `tx`/`td`/`tn`, `cn`/`cm`, `c1`-`c3`/`w1`-`w3`, `fin` (lag `max(6, ix)` d), `fin0`, `sv`, `fr` (own), masks `lv`/`lq`/`pk`/`pq`/`ck`/`ua`, `u1`-`u3`/`pu1`-`pu3`. `vdec` (on `(response, target)` change): `did`, `trg`, `prev`, `why`, `lvl`, `rl`/`rs`, `alt` (never evaluates waiting), `iv`, `bind`, `gap`, `est`, `el`/`es`/`kd`/`elr`. `vplan`: + `en` (1=heg/2=choam/4=gov), `imm`, `kr`, `soon`/`sd`. `bthreat`: `d`, `rt`. `bkill`: `leader`/`rival`/`rival_off`/`level` (`did`)/`war`/`truce`. |

### Economy, Building & Research

| Kind | Emitter | Reader(s) | Semantics & Non-Obvious Fields |
|---|---|---|---|
| `rdec`, `rsteer`, `rdev` | `rules/research/` | `econjoin.py`, `livecheck` | `rdec`: per-pick attribution (see Research joins above). `rsteer` (on change): `why` (`none`/`tree`/`have`/`nospeed`/`late`/`pick`), `pick`, `req` mask (`1` campaign, `2` grow, `4` passive, `8` defend, `16` cap, `32` choam), `n`, `eta`, `dl`. `rdev`: `start`/`done` (`q`, `pk`, `req`, `cost`, `dur%`, `st%`), `cut` (patent cancel by `by`, `hit` 1=active/2=queued, `prog%`). |
| `rchoam`, `rpass`, `afocus` | `rules/research/`, `rules/annex/` | `revcompare.py`, `livecheck` | `rchoam`: `plan` 1/0 (live CHOAM stake plan; sets/clears `req` bit 32). `rpass`: `live` 1/0 (special-region village owned/planned; penalizes Crafts Workshop unlock when 0). `afocus`: Annex focus (`set`/`drop`, `why` `heg`/`score`/`late`/`gone`/`swap`, `sl`, `lt`, `tx`, `sc`). |
| `bstart`, `bdone`, `rdem`, `bstall`, `mdead`, `hadd`, `oppcand` | `rules/econ.py`, `rules/mainrank.py`, `rules/factions/harkonnen/oppress.py` | `econjoin.py` | `bstart`/`bdone` (`onFinishConstruction` activation); `rdem` (replace demolition after `r=157`: `sc%`, `pk`/`ps%`, `sl`); `bstall` (`sn` structural Solari net/d); `mdead` (`Main_*` NaN: `space`/`use`); `hadd` (discrete Hegemony `v%` ×100); `oppcand` (no Oppression target, `n` counts villages before scoring and exclusions). |
| `oppgate` | `rules/factions/harkonnen/oppress.py` | Manual review | The mod overrode the engine goal check (`van`) to allow scoring. `mp` is stock before payment, `cpf` is free CP and `floor` is the minimum pre-cast stock. Throttled to once per faction per 60 game seconds. Confirm casts with `oppress`. |
| `opshield` | `rules/factions/harkonnen/oppress.py` | Manual review | Faction `f` skipped Spice village `s` during campaign mobilization. At most once per village per 60 game seconds. |
| `choam`, `chbuy`, `chtx`, `sphold` | `rules/choam.py`, `rules/siegespend.py` | `scorecard.py`, `econjoin.py`, `revcompare.py`, `livecheck` | `choam` (5 s post-day-30; maps `chfin`/`chlim`): `why`, `sh`/`bp`/`tot`/`open`/`mh`, `qb`/`qs` ×100, `cd`, `can` (20-lot; `8`=`BlockedBy` Portfolio Scrutiny), `can5`, `dk` (`buy`/`sale`/`dil`/`tot`/`none`), `dsh`/`dtot`/`dopn`/`dsol`, `need`, `eta` (99 none), `lim`. `chbuy`: stake pass (`why`, `m` `stake`/`route`/`bid`/`block`, `px`/`ceil`, `tgt%`, `free`, `war`, `vd`). `chtx`: engine `transactionHistories` (`src` `mod`/`ai`/`human`, signed `q`, `px` ×100, `tt`). `sphold`: skipped vanilla CHOAM buy under base siege. |

### Diplomacy, Trade & Council

| Kind | Emitter | Reader(s) | Semantics & Non-Obvious Fields |
|---|---|---|---|
| `dsend`, `dchk`, `dans`, `dlead` | `rules/dipobs.py` | `strategypairs.py`, `tradeledger.py`, `econjoin.py`, `steer/interface.py`, `revcompare.py` | Trade/pact hooks (`stl` `Normal`/`ForcePeace`, `ot` offer game s, `sres`/`rres` post-`offercap`, `sw`/`rw`, `st0`/`st1`, `gr`/`gt`). `dsend.tc` = `ImproveRelations` quote (charged ONLY if offer includes `ImproveRelations`). `dchk` (treaty offers): `ic`/`ir` (max 5), `uks`/`ukr` (1 Res/2 Trade/4 Pol/8 ImpRel), `tds`/`tdr` (1 Spice..32 Water), `ad` (`-1`/`0`/`1`), `mo`. `dans`: `confirm`/`refuse`/`cancel`, `age%`, `exp`, `why` (`orig`/`lead`/`confirm`), `fr`. `dlead`: leader-funding gate (`dn`, `dfc`, `fed`, `rt`, `rsp`). |
| `dwar`, `dtrt`, `dbrk`, `dtend`, `dstat`, `pdec` | `rules/dipobs.py`, `rules/pairs.py` | `strategypairs.py`, `scorecard.py`, `strategyreview.py`, `steer/*`, `revcompare.py` | `dwar` (`r=1` declared), `dtrt` (`re=1` renewed), `dbrk` (never AI-chosen), `dtend` (`age%`, before enclosing `dwar`/`dbrk`), `dstat` (status change; war without `dwar` = unrouted). `pdec` (5 s live / 60 s `wait`): `act` (`war`/`truce`/`force`/`blocked`/`wait`), `why` (proposal or wait cause `plan`/`armies`/`bought`/`quote`/`reserve`), `st` (0/1/2), `live`/`lost` masks (bits 0..7: `dmz`/`pguard`/`bk`/`coalition`/`force`/`break`/`stand`/`pledge`), `hold`, `M`/`E`, `inf`/`res`, `vd`. |
| `tneed`, `tcand`, `tdec`, `tquote`, `tlink`, `tsend`, `tsettle`, `tpay`, `tin` | `rules/trade.py`, `rules/tradegoods.py`, `rules/pactkeep.py` | `steer/requests.py` (`tquote`), `livecheck` | Spice-shortfall & goods trades (all carry `vd`). `tneed` (`set`/`clear`), `tcand` (`sp`/`cp`, `acc%`), `tdec` (skip counts `nw`/`nl`/`nh`/`nr`/`ns`), `tquote` (over-bound goods deal for steer menu, unsent), `tlink` (`old`/`new` `ot`), `tsend` (`r` ≥0 EReason; `-2` busy, `-3` foreign draft, `-4` no draft, `-5` items, `-6` weights, `-7` untradable, `-8` treaty locked; `stl`), `tsettle` (`src` 1=confirm/2=refusal/0=stock delta `d`), `tpay` (`ok=1` paid), `tin` (refused incoming `tax`/`reserve`/`auth`/`war`). |
| `spxhold`, `spxout`, `spstep`, `bmkt`, `qhold`, `taxat`, `taxpre` | `rules/trade.py`, `taxprobe.py`, `blackmarket.py`, `questhold.py` | observer only | Tax guards/probes. `spxhold`/`spxout`: Spice exchange ratio raised (`tr%`->`want%`) or uncloseable. `spstep`: Spice drop `>10` near tax. `bmkt`: black-market Spice (`buy`/`fail`/`short`/`poor`). `qhold`: blocked Spice quest near tax. `taxat`/`taxpre`: `Contract.nextContract` settle & pre-tax (`w=0` ≤130 s, `w=1` ≤12 s; `ok`, `has`, `b879`/`b880`/`mul` ×100). |
| `cnf`, `cnr`, `cnv`, `cnpay`, `cnest`, `cnobj`, `cnasm`, `cnact`, `cnplg` | `rules/council*.py`, `ballotreq.py`, `ballotviews.py`, `councilpledge.py` | `pilotcheck.py`, `econjoin.py`, `steer/*`, `livecheck` | Council (`n` = 1-based council; maps `cnfin`/`cnlim`). `cnf` (`us=floor(cv+inf)`, `pi`, `cap`), `cnr` (`v0`/`v1`, `wi`/`wk`, `own`, `gov`, `grem%`), `cnv` (`v`, `fr`, `w`), `cnpay` (pre/post `inf`/`au` vs `pi`), `cnest` (`soon` 270 s pre-open; `lim` `hold`/`next`/`charter`/`inel`/`off`), `cnobj` (`none`/`deny`/`dilute`/`hold`/`pursue`/`pursue/wait`/`watch`), `cnasm` (pre-ballot agenda). `cnact`: clicks (`invest`/`surp`/`nosurp`/`block`), ballots (`vote` with `vd`/`ch`/`sk`/`ag`/`fl`/`cgs`/`cgr`/`ab`/`ak`/`df`, `request`/`lead`/`terr`/`prop`), trims/hold (`abstain`/`trim`/`lost`/`cut`/`topup`/`zero`/`reroll`/`commit`). `cnplg`: v4 pledge mutations (`reclaim`/`restore`/`place`). |

### Espionage & Assassination

| Kind | Emitter | Reader(s) | Semantics & Non-Obvious Fields |
|---|---|---|---|
| `asnskip`, `asnstop`, `opatg`, `opatk` | `rules/opsbrain/assassin.py`, `asnrace.py` | observer only | Attacker side. `asnskip`: `why` `1`=not Hegemony, `2`=`eta < need`, `3`=low Faction agents, `4`=post-`asnstop` block. `asnstop`: cancelled unfinishable racer kill. `opatg`: target changed (`cia`=engine truth, `race=1`). `opatk`: `start`/`det`/`prog` (20% steps)/`cancel` (`ic=0` cells lost, `ic>0` treaty/defeat/player)/`done`, `pc`/`dc` ×100. |
| `opag`, `agmove`, `opbuy` | `rules/opsbrain/agents.py`, `buying.py` | `aireport.py`, `livecheck` | `opag` gives the top category (`la` Landsraad). `agmove` records source `src`, destination `dst` and destination count `n` after a successful transfer. Archives through #134 omit `dst`. `opbuy` (120 s / 30 s on count or home-danger change) lists `cand` (affordable), `drop` (filtered/unaffordable), `due`, `as`, `aqi`/`aqs` quotes. `home` flags a threatened main base. `mech` flags a visible mechanical threat near a base during that alert. `kr` is the campaign Intel reserve before defensive exceptions. |
| `opcast`, `opfail` with `why=basedef` | `rules/opsbrain/fieldops.py`, `bkjam.py`, `rules/factions/harkonnen/operations.py` | match review | `hp` gives base life in percent. Older `lr` truncated the fraction to 0 or 1. `nh` counts nearby attackers. Poison reports those losing supply in the region (`nl`), Drugs reports local friendly infantry (`inf`), and Vapors reports nearby enemy and regional friendly infantry power (`enemyInf`, `allyInf`). |
| `opsurv`, `opcell`, `opcfail`, `opvan`, `opinv`, `opcsf` | `rules/opsbrain/slots.py`, `ops.py` | `aireport.py`, `livecheck` | Defense side (episode = `opsurv` between `m=0`; joins `opatk.to == opsurv.f`). `opsurv`: `m` (`1` detected, `2` search, `4` held), `bys`/`pcs` ×100, `ci`. `opcell`/`opcfail`: slot drop/fail (`det`/`bkdrop`/`end`, `fb=1` protected op, `er`). `opvan`: vanilla op (`cf` cell in zone, `cn` neighbour cells). `opinv`: cleared `nc` cells. `opcsf`: CellSearch filter drops. |
| `opcfb`, `opcast` | `rules/opsbrain/casting.py`, `rules/factions/harkonnen/` | `aireport.py`, `logdata.py`, `logfeedback.py`, `scorecard.py`, `econjoin.py`, `razecheck.py`, `revcompare.py` | `opcfb` (Atreides base `< OPS_CFB_LIFE` with Cease Fire): `l`/`fc` ×100, `lpm`, `ttf` (`99999` not losing). `opcast`: `MCeaseFire why=base` adds `ttf`; `MToxicVapors` (`defend`/`siege`, `L`/`Lo` expected enemy/friendly power lost). Drugs and Sleeper report local allied armies `n` and non-mechanical recipients `inf` in field and base fights. For pillage Drugs, `inf` counts fighting infantry in reach, `M` gives local order power and `H` gives opposing power. Refusals log `opfail`. |
| `opcast` with `why=empirical` | `rules/factions/vernius/operations.py` | match review | `nf` counts visible fighters in the chosen region. `regions` counts distinct candidates before engine approval. `attempt` is the one-based position accepted in descending fighter count. Older rows have only `nf` among these fields. |
| `opcast` (Extraction Network), `exn` | `rules/factions/smugglers/operations.py` | match review | `MSmugglingOperation` records nearby eligible ground power `U` for both `extract` and `flee`. `zs` is the village, `s` on a siege is the order target. `exn` reports accepted follow-up Moves `n` toward village `s` on a sampled pass. Neither row confirms arrival or survival. |

### Roleplay & Steering

| Kind | Emitter | Reader(s) | Semantics & Non-Obvious Fields |
|---|---|---|---|
| `rpon`, `rpoff`, `rpblk` | `rules/roleplay.py`, `rules/pairs.py`, `rules/ops.py` | `scorecard.py`, `strategypairs.py` | `forbidDeclaration` bans. `rpon`: `until` (int game s or null), `rule` (`-1` `adv`), `src` (`scn`/`adv`). `rpoff`: `expired`/`removed`/`replaced`. `rpblk`: voluntary war/op blocked before `checkDeclareWar` (`src` `dmz`/`pguard`/`bk`/`order`/`op`; `op` omits `to`/`s`, adds `op`). |
| `gsess`, `gcap`, `gfile`, `gack`, `gfx` | `rules/goals.py` | `logfeedback.py`, `steer/*` | Goal transport: `gsess` (`tok`), `gcap` (`rq=7`, `cmd=63`, `v=4`), `gfile` (`size`/`read`/`json`/`format`), `gack` (`accepted`/`rejected`/`duplicate`), `gfx` (`boost`/`nocand`/`lead`/`wait`/`holdend`/`expired`/`invalid`/`done`). |
| `greq`, `gcmd` | `rules/goals.py`, `rules/*pledge.py` | `steer/interface.py`, `steer/requests.py` | `greq` (v3 stages, `late=1` if behind): `rid`, `st`, `owner` (`hook`/`trade`/`ballot`), `link`, `cost`. `gcmd` (v4, `did` int, `edid` conflict): Voting (`pledgeVote`), Trade (`quoteTrade`/`commitTrade`), Peace/Rev (`seekTruce`/`keepPeace`/`reviseDecision`). |
