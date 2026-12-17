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
   is always the same kind even through a dynamic register: `f`, the faction's kind, is `str`. A value read with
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

## Cost row (rules/cost.py; measurement only, nothing reads it but `mod log`)

`cost` {k, a}: one row per 60 game s for the whole match (not per faction: no `f`). `a` = [{s section, us total microseconds
since the last row, n calls}] for every section called since then (the sections are listed in rules/cost.py and
docs/TESTBED.md "Measuring"); `k` = how many. `mod log` sums them (`logfeedback.cost_summary`). Not written under
`"switches": {"COST_LOG": false}`.

## Diplomacy rows (rules/dipobs.py; observer only, nothing reads them)

One row per transition (and per `breakTreaty` attempt), from the engine's own transaction methods, so the vanilla AI, our rules and a player are all seen. The declarations are made by `_log_ev` as for every rule row (no `logschema.py` change: all rows exact, every field present, null when its fact could not be read). Order of rows at one game second is the order of the calls: a ForcePeace send logs its `dans` (the receiver's auto-confirm) before its `dsend`.

| kind | when | state it says |
|---|---|---|
| `dsend` | `sendTrade` returned | r = EReason (tools/ereason.json): 1 Success = **sent**; else the draft was refused locally (MissingResources, WarGracePeriod, AlreadyPendingTrade, ...; CannotProposeToFaction with a `dlead` row at the same second = our funding rule) and nothing left. `cost` = the propose cost. `sres` = what the sender gives (the quantities `rules/offercap.py` caps: <= ceil(0.5 x stock) per resource for an AI-generated offer); no separate row for the cap. |
| `dchk` | after the `dsend` row of a send whose either side lists a treaty (every agreement or pact bundle, sent or refused) | the facts behind `implSendTrade`'s local refusals, read before the original runs (read only): `f` / `to` / `r` / `ot` as the `dsend` row; `ic` / `ir` = `HTrade.getItemCount` of the sender's / receiver's side (the engine compares each with 5: resources + treaties + 1 for agents); `uks` / `ukr` = bit mask of the sender's / receiver's `hasUnlocked(ETTreaty)` over ResearchAgreement (1), TradeAgreement (2), PoliticalAgreement (4), ImproveRelations (8) (the engine checks the sender only); `tds` / `tdr` = bit mask of the resources the sender / receiver may trade with the other (`getTradableResources`) over Spice (1), Solari (2), Plascrete (4), Intel (8), Influence (16), Water (32); `ad` = the sender's `TradeManager.activeTrade` against the trade sent (-1 none, 0 another draft, 1 this one, compared by the identity of the give list); `mo` = 1 when the TradeManager belongs to the sending faction. A field is null when its read threw. tools/tradeledger.py names the failed check from these (`failed_check`). |
| `dans` act `confirm` | `confirmTrade` returned | r 1 = **accepted and settled** by the engine; TradeExpired = no request was pending: after our refusal of a failed confirm (or the expiry) vanilla's answer alert keeps re-confirming the sender every AI tick until it dies (rows with `ot` null, over one trade duration). It changes nothing (no escrow, no blocked pair), so `mod log` counts it as `stale re-confirm` noise, never as a failed confirm. |
| `dans` act `refuse` | `refuseTrade` returned | **refused**; `exp` 1 = **expired** (age >= the trade duration, the engine's own `regularUpdate` refusal). |
| `dans` act `refuse`, `why` `confirm` | the wrapper refused a request whose confirm failed | `fr` = the failed confirm's EReason (Invalid, MissingResources); `r` = the refusal's. Logged right after the failed `dans confirm` row of the same offer; the sender's escrow is refunded and vanilla stops re-confirming it every tick. Every `dans` row has `why` (`orig` the original's answer, `lead` the leader gate, `confirm` this) and `fr` (-1 unless `why` confirm). |
| `dans` act `cancel` | `cancelTrade` returned | the request `from` sent was **removed without an answer** (a spy stole an agent in it, or the network rpc); the engine refunds nothing. `exp` is 0. |
| `dlead` | right after the `dsend` / `dans` row of a deal that would fund the leader our response targets (`rules/dipobs.py` `_leader_gate`) | `act` send (the offer was ours: `dsend` r = CannotProposeToFaction when refused) or answer (the offer was theirs: the `dans` row says `refuse` when refused); `f` us, `to` the leader; `dn` bool refused; `dfc` bool allowed because what we get is Spice against our own tax shortage; `fed` the resource the leader gets (Spice / Influence / Solari); `rt` the leader's route (`bkrt`: heg / choam / gov); `rsp` our response (intervene / disrupt / deny); `ot` the offer id. One row per deal that feeds; no row when the gate does not apply. |
| `dwar` | `declareWar` returned | r 1 = war declared; else the engine's refusal (PeaceGracePeriod, MissingResources, ...). |
| `dtrt` | `startTreaty` returned | the **observed effect**: the treaty `k` exists between `f` and `to` (`re` 1 = already active, only renewed). |
| `dbrk` | `breakTreaty` returned | the **attempt** to cancel treaty `k` (`f` = the breaker, `to` = the other; r = EReason, ImproveRelations is always refused). Callers: the UI's treaty window, the network rpc, and `State.setDiplomaticStatus` for each treaty between the pair with flag 1<<4 when their status changes; never an AI decision. `st0` / `st1` = `f`'s status with `to`. Its effect is the `dtend` that follows. |
| `dtend` | `endTreaty` | treaty `k` of `f` and `to` removed, `age%` = its age. Logged after the original returns, so an `endTreaty` that `declareWar` or `breakTreaty` makes inside itself is logged BEFORE that call's own `dwar` / `dbrk` row at the same game second. |
| `dstat` | `State.setDiplomaticStatus` returned, and the status changed | the pair's status changed, **whoever caused it** (a declared war, a treaty, treason by `Faction.onHostileAction` on a pair with or without a treaty, a `HEffect.fireEffect`, the console): the engine's one status writer, so no path bypasses it. `f` = the faction the call names first, `to` = the other, `st0` / `st1` = `f`'s status with `to` before / after (one row per change; a write of the same status, an ally pair or an undiscovered one logs nothing). No caller field: read the rows around it. **Reconstruction:** a war is a `dstat` with `st1` War; it is routed when a `dwar` of the same pair (either direction) is at the same game second (`declareWar` calls the writer, so its `dstat` comes before its `dwar` row); a war with no such `dwar` is **unrouted** (treason, an effect; counted by `plan consistency: unrouted war`, which falls back to a `dbrk` of `st0` War on logs without `dstat`). A truce or tribute is a `dstat` with `st1` Peace / TributeLiege / TributeSubject and the `dtrt` that follows. |

Fields (`f` / `to` or `from` = the directed pair, acting side first): `r` EReason index; `stl` Normal | ForcePeace; `ot` offer id = trade.time (game s at proposal; equal on the `dsend` and the `dans` of one offer); `age%` x100 game s the request waited (dans) / the treaty lived (dtend); `exp` bool; terms `sres` / `rres` (Std.string of the sender's gift / ask, `[{qty, res}]`, cut at 240), `sw` / `rw` their weights as stored on the trade (the receiver's value judgement refuses when sw < rw; a refusal with sw >= rw came from another check: the Spice contract guard, the upkeep trait, or the peace gate, whose `peace` row is at the same game second), `sag` / `rag` agent counts, `stre` / `rtre` treaty ids per side (a bilateral treaty sits on both); `st0` / `st1` the acting faction's diplomatic status with the other (String, "War" ...) before / after the call; `gr` / `gt` the acting faction's capture goal revision and target id, `bk` its base-kill level (null: none). The offered side is the sender's `sendRes`; "both directions" are `sres` vs `rres`.

Reading rules (the reader derives these, no row says them): **draft** = the `dsend` arguments (a draft that never reaches `sendTrade` is invisible); **sent** = `dsend` r 1; **accepted** = `dans confirm` r 1 (settled by the same call: the engine moves the resources and starts the treaty inside it; `dtrt` is the separate observation of the pact); **refused** = `dans refuse` with exp 0; **expired** = `dans refuse` with exp 1; **uncertain** = a `dsend` r 1 with no `dans` for the same `ot` once `HTrade.getTradeDuration` (days) has passed, or `dans` r other than 1 / TradeExpired. Match offer ids on (`f`/`to` pair, `ot`).

Reconstruction (everything below comes from rows, the marked parts from the rule that fixes the reading):
- **Resource exchange**: `dsend` (r 1, terms) -> `dans confirm` r 1 with the same pair and `ot`. What moved is the terms: settlement is escrow (the sender's list leaves its stock at the `dsend`; at the confirm the sender gets `rres`, the receiver gets `sres`; a refused or cancelled offer refunds the sender). `snap` rows (30 game s, no Intel, mixed with income and other trades of the same window) can only roughly confirm it; no row repeats the stocks per transfer. `sres` is the quantity after `rules/offercap.py` (it trims inside `doTrade`, before `sendTrade`); the uncapped quantity is not logged.
- **Bilateral pact**: `dsend` with `stre` / `rtre` = [ImproveRelations] -> `dans confirm` -> `dtrt` (the pact exists, logged before the `dans` row of its own confirm) -> `treaty` rows (orders narrowed). A `dtrt` with no `dans confirm` of the same pair after it at that game second was not made by a trade: it follows a council resolution (`cnr` rows at that second). Its end is a `dtend` whose `dwar` of the same pair follows at the same game second with `st0` Peace: the war declaration ended the treaty inside its own call (inferred from that order and `st0`; the `implDeclareWar` closure that does it was not decompiled). A `dtend` with no `dwar` would be the duration expiry in `DiplomacyManager.regularUpdate` or a `dbrk`.
- **Refused / expired offer**: `dans refuse` with `exp` 0 = refused, `exp` 1 = expired. Offers to AI receivers are answered inside their `proposeTrade`. Who refused is read from the `peace` row of the same game second (our gate) or its absence (vanilla's judgement); why from `sw` vs `rw`.
- **Forced truce during occupation**: `pdec act force` (`s` = our occupied structure, `hold` the occupation we keep) -> `dans confirm` stl ForcePeace (the receiver's auto-confirm, before the `dsend` row, `cost` = the Influence) -> `dtrt` -> `stop` rows `src AIOrders.onEvent why Cancel` of the occupier's siege orders (target our structure) at the same game second. `fpeace` carries the same `s` and the refusal reason (r 16 / 29) of the attempts that did not run.
- **Not needed**: a session id (one log = one match; an offer is (pair, `ot`), a treaty (pair, `k`, `dtrt` game second); every case above matched on these) and an objective id beyond `gr` / `gt` / `bk` on the rows.

Not observed: the Influence a forced treaty cost beyond `cost`, the orders a new treaty cancels beyond the `stop` rows (treaty-scope), human offers' UI draft, the uncapped quantity before `offercap`, the stocks per transfer, and why a vanilla refusal came from the Spice contract or the upkeep check rather than the weights (inferred by `sw` >= `rw`).

## Pair decision rows (rules/pairs.py)

`pdec` is the one decision per directed pair (`f` = us, `to` = the other faction) from `aimod_pdec`, every 5 s while a producer's proposal for the pair is live. It is a decision log: no rule reads it. `act`: `war` / `truce` / `force` = the engine mutation was made (`r` = its EReason, 1 Success; the row of the producer's old shape follows it: `dmz` / `pguard` act war, `bkill` act war / truce, `fpeace`), `blocked` = the engine's predicate (`checkDeclareWar`, `checkStartTrade`) refused before any mutation (`r` = the reason, recorded as the pair's wake condition), `wait` = proposals were live and none could run (once per 60 s per pair, `r` the last refusal of the pass or -1 when only wake records held; `why` `plan` = a dmz / pguard war waits because our victory response targets another faction, `why` `armies` = the war waits because the last refusal was UnitsInEnemyTerritory (r 74) and an army of ours still stands in a zone the victim owns, `why` `bought` = a dmz / pguard war waits because the ForcePeace we bought over a structure still holds (that structure is ours), `why` `reserve` = a war other than the base-kill war waits because Influence - the engine's quote for that war (`HDiplomacy.getWarDeclaringCosts`) is under the council reserve `res`, and the same for `order` rows: act blocked, the order ends). `why`: the proposal that won or was refused (`dmz`, `pguard`, `bk`, `coalition`, `force`), `order` = vanilla's `AIOrders.addOrder` completion declaring war on the target of a new ArmyFight / ArmySiege order (a Move, Investigate* or SendAssassin order at a peace partner makes no row and no war) (act war: we declared it; act blocked: refused, the order ended with reason Invalid; row throttled 60 s per pair; `live` / `lost` 0, `n` / `cap` / `oa` -1, `s` the order's target), `none` for a wait. `st` the stance (0 none, 1 leader, 2 coalition member). `live` / `lost`: bit masks over the proposals (bit k-1 of kind 1 dmz, 2 pguard, 3 bk, 4 coalition, 5 force): live at the pass, and forgone (live minus the executed one). `n` / `cap` / `oa` the dmz observation of the pair (border villages, neutral villages it captures, age of the read in s; -1 when none), `s` the proposal's structure, `hold` the structure we hold a siege on (the occupation the action may cost), `M` / `E` army powers, `inf` our Influence, `res` the council Influence reserve (rules/council.py `inf_reserve`; 0 none). Not logged: the wake condition values (the `dwar` / `dsend` rows show the next attempt).

## Roleplay policy rows (rules/roleplay.py, rules/pairs.py, rules/ops.py)

`rpon` records each scenario rule on the first lookup, pair pass or adviser update for that actor. It also records
each new or changed adviser entry. Fields are `f` (actor), `to` (victim), `until` (integer part of the end time in
game seconds, null for the whole match), `rule` (scenario list index or -1 for an adviser entry) and `src` (`scn` or `adv`).

`rpoff` closes the entry for actor `f`, victim `to` and source `src` (`scn` or `adv`).
Its `why` is `expired` on the first sweep after expiry, `removed` when the adviser drops a victim, or `replaced`
when the expiry changes. A replacement's new `rpon` follows at the same game time.

`rpblk`: a voluntary war the policy refused, instead of the `pdec` wait / blocked row of that decision (the refused pair never reaches `checkDeclareWar`: no engine refusal, no wake record, no `dwar`). `f` actor kind, `to` victim kind, `src` the writer (`dmz`, `pguard`, `bk` = the pair decision's proposal; `order` = vanilla's order completion, which then ends with reason Invalid; `op` = a vanilla hostile operation vetoed for an actor that holds any ban), `by` the ban entry's source (`scn` / `adv`; null for the `op` variant), `rule` / `until` those of the table entry that refused (`rule` -1 for an `adv` entry), `s` the structure the opportunity is about (null for `op`), `M` / `E` army powers, `st` the stance (0 none, 1 leader, 2 coalition member), `live` the proposal bit mask of the pass (as in `pdec`), `inf` our Influence. Throttled per pair and `src`. The `src` `op` variant has no `to` (the target is unknown before launch): `f`, `src` op, `op` (the vetoed operation, e.g. MMaraudersRaid); the report counts it per actor, not per pair.

`dtru`: an army of a faction at Peace with `f` that `f`'s defense logic would have taken for an enemy and dropped (rules/army.py defense-truce / peace-targets). `f` the faction whose logic dropped it, `a` the army, `to` the army's owner, `src` `defense` (checkStructures' Defense group), `defworm` (addOrder's Defense worm test) or `action` (checkActionOrder's ArmyFight). At most once per faction per 30 s. It is the "treason avoided" record of a banned pair.

`goalfx` rows: `gfx` `st` `done` (f, rev, tgt, age) = the held capture goal's village is owned by the faction (any way); it ends the goal for good.

`gcap` (rules/goals.py, with `gsess`): `rq` bit mask of the request kinds this build has an owner for (bit i = `goalspec.REQUEST_KINDS[i]`), `v` the highest goal-file version read.

`greq` (rules/goals.py `request_report`, all fields present): one row per stage of a v3 request. `f` faction kind, `rid` request id, `rev` the revision that admitted it, `st` the stage (`attempt`, `sent`, `settled`, `refused`, `failed`, `blocked`, `expired`, `unknown`, `effect`), `why` a literal reason (`ok`, `control`, `lapsed`, or the owner's), `owner` the owner's literal (`hook` for the probe), `eng` the engine's result text (empty when none), `link` the offer or ballot id (0 none), `cost` what the engine took (0 none), `nx` game s of the next review (0 none), `late` 1 when the stage was already passed (logged, record unchanged). Admission is the `gack` row, not a `greq`.

## CHOAM stake row (rules/choam.py `_stake_buy`)

`chbuy`, all fields present: `f` faction kind, `why` (`build` a purchase toward the target, `keep` a purchase after the target was reached once and dilution took it below, `price` the lot's average price `px` was above `ceil` and `buyShares` was not called, `budget` the lot did not fit the budget and `buyShares` was not called, `refused` `buyShares` returned a refusal), `m` the mode (`stake` / `route` / `bid`, which sets `tgt%` 30 / 45 / 50 and `ceil`), `px` the lot's average Solari per share (quote x price impact), `ceil` that mode's ceiling in Solari per share, `eta` the faction's own finish estimate in days (the `choam` row's, 99 = none; the bid starts within `CH_BID_D`), `n` shares bought (0 when not bought), `cost` Solari the purchase took (stock before minus after), `sh` / `sh1` shares before / after, `bp` / `bp1` ratio in basis points before / after, `tgt%` the target share x 100 (30 = 30%), `can` the `EReason` index `buyShares` returned (1 = Success; 0 when not called), `tot` total shares, `free` stock minus vanilla's reserved Solari. A purchase logs every time; a pass that did not buy (`price` / `budget` / `refused` / `pool`) logs at most once per `CH_REFUSE_LOG` s per faction.

`chbuy` `why` `pool`: no share was open, `buyShares` not called. The lot is `min(CH_BUY_LOT, open)` (the engine takes any amount), `open` is the pool at the decision, `n` the lot bought.

Share-change attribution (rules/choam.py; read-only, no market call, no decision re-run, no random draw). `choam` rows gain `can5` (the refusal reason of the lot WE buy; `can` stays the 20-lot vanilla tries), `dk` (`buy` / `sale` / `dil` = CHOAMDilution: shares and total both fell / `tot` = only the total moved / `none`) and the deltas against the faction's previous pass `dsh` shares, `dtot` total, `dopn` pool, `dsol` Solari (all 0 at the first sight). A `can` / `can5` of 8 is `BlockedBy` (Portfolio Scrutiny: `Res_EconomicInvestigation` blocks buying; a sale then pays Hegemony instead of Solari, `qs` 0, `dsol` 0); the row is also written when `can` or `can5` changes. `chtx`, all fields present, one row per settled transaction of the engine's own record (`transactionHistories`, written when `buyShares` / `sellShares` succeeds, whoever calls it): `f` faction kind, `src` (`mod` a buy at the game time of our own purchase, `ai` any other routine of an AI faction such as vanilla's checkCHOAMShares, `human`), `q` signed lot, `px` settled price per share x100, `cost` q x price, `tt` the record's game time. Join a `choam` row's `dsh` to the `chtx` rows between the two passes; a change with no `chtx` row (`dil`, a defeat, a generation) has no buyer.

## Match end row (rules/winend.py; read by tools/winrow.py, which ends `mod match`)

`win`, once per match, exact: `v` the EndReason constructor, `f` the winner's faction kind, `blk` 1 when the testbed blocks that victory (the game goes on), 0 when the game really ends. Details in TESTBED.md.

Reading it (tools/matchoutcome.py `classify`): `blk` 0 with a faction as `f` is a verified win (reward 1 to `f`, 0 to the other participants); `blk` 1 is a milestone: the engine condition was reached under a blocked rule, the review is cut at that row, and the emitter writes only the first crossing, so later silence proves nothing. No row is a null reward for everybody: `timeout`, `missing_hook` (the build's schema has no `win`), `truncated`, `unknown_winner`, `unknown_stop`. The row does not say which victories the engine had enabled: that is the launch record's scenario (`engine_routes`), apart from `vplan.en`, which is the planner's view (`_routes_enabled` reads "none enabled" as all three).

## Archive metadata read by the outcome tools (tools/logarchive.py)

`.meta.json` (format 3, covered by `metadata_sha256`) has, besides `installed_boots`, `crumbs` and `memory`: `launch`, the scenario `mod testbed on` resolved and the facts around it (`status` `bound` when a `mod match` record fits the log, `bound_launch_only` for a hand-played game, `unknown` with a `why` otherwise; fields `at`, `scenario` (resolved), `scenario_sha256`, `git` revision / dirty, `pack`, `boot_sha256`, `goals_sha256_at_launch`, `setup` (factions, slot, seed, controls, difficulty, blocked / enabled victories, fog, speed, levers, `unknown` list), `match` (minutes, time cap, `stop` `win|time|frozen|crash|unreached|error`, `end` line, goals hash at the end)), and `health` (`mod log`'s HEALTH line). Archives made before these fields have none: their launch facts are unknown, never filled from today's scenario.

## Council rows (rules/council.py; observer only, nothing reads them except the maps below)

All rows exact (every field present, null when it could not be read); `f` is a faction kind, `n` the number of the council that closes (1 = the first).

| kind | when | fields |
|---|---|---|
| `cnf` | `LandsraadManager.closeVotes` is entered (before the Influence is paid and the ballots counted), one per living faction | `inf` Influence stock, `cv%` net rate of resource CouncilVote x100 (the vote income), `us` `getFactionSpendableVotes` (the engine's usable votes = floor(cv + inf)), `pl` votes cast over all resolutions (free ones included), `pi` Influence `closeVotes` will pay (`getFactionPlacedInfluence`), `cm` confirmed, `acc` has a Landsraad seat, `sd` Standing |
| `cnr` | after the count, one per resolution of the council | `r` kind, `nc` choices with a vote entry, `v0` / `v1` total votes of the first / second choice (`v0` > 0: applied), `wi` winning choice (0 faction, 1 yes / no, -1 unread) and `wk` its faction kind / yes / no, `own` the faction holding that resolution's application now (a charter's owner), `gov` the Governor charter holder and `grem%` its remaining days x100 (-100: none) |
| `cnv` | after the count, per resolution and faction with cast votes | `r`, `v` votes cast, `fr` free votes on it, `w` voted for the winning choice |
| `cnest` | the per-faction Governor estimate changed its limit, first seen, or 300 s passed | `why` seed / chg / beat, `lim` hold / next / charter / inel / off, `d%` days x100 to its earliest Governor win (0: none), `el` eligible now, `hold` sitting governor, `sc` Governor charter score, `ch` charter chosen for the next council, `cs` best score among the other eligible charters, `nx%` days x100 to the next council (0 inside one), `gov`, `grem%`, `n` councils held |
| `cnobj` | an AI faction's council objective changed (`none` / `deny` / `dilute` (deny on a CHOAM leader with a small own stake: the CHOAMDilution vote) / `hold` / `pursue` / `pursue/wait` = pursuing, but the Influence stock does not pay the clicks to beat the other charters: no click, nothing reserved), first seen included | `obj`, `rs` victory.py's response, `rsv` Influence reserved for it (CN_RESERVE), `sc` Governor charter score, `cs` best score among the other eligible charters, `tg` the score to reach (max of 50, `cs` + 1; 0 outside pursue), `rdy` 1 when the charter is the next council's, `el` eligible, `hold` sits on the charter |
| `cnact` | the objective acted: act `invest` (one `LandsraadManager.investOnCharter` click), `vote` (the ballot after vanilla's `placeVotes`) or `trim` (vanilla's ballot cut to the reserve while our resolution is absent: `r` none, `n` Influence still paid, `want` the reserve, `inf` stock, `inf2` paid before the trim) | `r` charter / resolution kind, `n` score after the click / votes now on the resolution, `want` the score to reach (invest: max of 50 and the best other charter's + 1; also `cs` and `tg` on an invest row) / votes asked, `cap` / `ld` / `sd` on a `vote` row (every vote the engine still takes; the leader's bound = the votes on its choice now + its `getFactionVotesLeft` while it has not committed, `deny` only; the votes already on our choice; `nd` / `pl` / `va` on a deny row: the uncommitted factions publicly at war with the leader (their `getFactionVotesLeft` summed in `pl`: assumed, unconfirmed, never counted, no share of the margin is assumed paid by them; another faction's `cnobj` is never read) / the votes the other uncommitted factions may still cast on the leader's choice; `deny` asks the whole of `ld` + 1 - `sd` (the votes already on our choice) plus `va` when affordable, rounded up to 10, at most `cap`, 0 when covered; other objectives ask `cap`), `inf` Influence stock before, `inf2` stock after the click (invest) / Influence the ballot will cost at the close (`getFactionPlacedInfluence`, vote), `obj`, `res` EReason index of the click (1 = Success) / 1 when the engine took every vote asked, else 0 Diplomatic Congresses ballot (the Landsraad resolution, not a council objective): `obj` `diplomatic_congresses`, `r` DiplomaticCongresses, `pl` the votes the other factions at war with the leader may still cast (assumed, unconfirmed: logged, never counted); `want` 0 when the margin against the leader's choice cannot be covered by our votes plus the votes already on our choice. Every `vote` row also carries `ch` (the ballot's own choice: the candidate's faction kind, or `yes` / `no`), `sk` (the factions whose votes were on that choice when we voted, `,` separated, `MinorHouses` included; empty when none), `ag` (Diplomatic Congresses: 1 when the candidate came from the public first pass, the pick every voter reading the same list makes; 0 for the per-voter fallback and for other objectives) and `fl` (`keep` when a Congress ballot was not coverable and no Influence was spent, else `-`), and the observed conduct of the apparent allies: `ab` (factions publicly at war with the leader that had already voted with nothing on our choice, they abstained or backed the leader or a rival; each is also recorded in the pair map `cncd`, game time, read only by our own ballot), `ak` (their kinds, `,` terminated) and `df` (uncommitted factions at war with the leader that did so at an earlier ballot within `CN_DEF_TTL` s: left out of `pl`). One row per ballot we place (once per council and resolution, so it is sparse). Join to `cnf` / `cnr` by game time (the council number is not known at the ballot). |

`join` rows (siege-join) carry `win` (s): the forecast window the sizing used (an owned village: the siege gate's `siege_window`; else 90); fields in TESTBED.md "Siege launch forecast row".

Maps (ObjectMap, not saved): `cnfin` faction -> f64 days (`hold`: the engine's remaining governor time; eligible: days to the next council + the tenure 30 / 25: a lower bound that assumes the Governor charter is on that council's agenda and the faction wins it; absent when `inel` / `off` / no main base) and `cnlim` faction -> String. `rules.council.gov_finish(fb, b, cx, fac, dst, missing)` loads `cnfin`.

## Assassination rows (rules/opsbrain/assassin.py, slots.py, buying.py, agents.py, ops.py)

Observer rows on change, from the engine's own reads (no decision rerun, no randomness). Attacker: `opatg` (f, to, was, lv, ag, cia: the
assassination target changed; `cia` is the target's counter-intel agent count read from the engine, not what the attacker knew),
`opatk` (f, ev start / det / prog / cancel / done, to, pc x100, det, ic cells, dc detection threshold x100, uin / uso running Intel /
Solari upkeep, intel, sol; `cancel` with ic 0 is vanilla's cells-lost withdrawal, ic > 0 a treaty effect / defeat / player; `prog` once per
fifth of the cap), `opag` (f, top, ag: the category our ranking offered first for an unassigned agent, per change), `opbuy` gains sol, as
(the Assassination candidate's target), aqi / aqs (`MissionManager.getMissionCost` Intel / Solari quote, 0 = not a candidate). Defense:
`opsurv` keeps m / p (mask 1 detected, 2 search started, 4 held), now one row per mask or detection-count change, with `bys` / `pcs` (every
attacker's kind and progress x100, engine order; `by` / `pc` = the first) and `ci` (our counter-intel agents); `opcell` / `opcfail` gain
fb (1: the response took a protected op because every held one was) and sol; `opvan` gains cf / cn (a cell in the searched zone / the number of
neighbouring zones of the searcher with one: the inputs of the engine's Found / Maybe / Failed result); `opinv` (f, v, nc, by: an
Investigate order ended on village v and destroyed nc cells); `opcsf` (f, n, drop: the Cell Search candidate filter left out `drop` located
villages of `n`). Joins: a detection episode = `opsurv` rows of one f between m 0 transitions; its searches = `opvan` CellSearch of f between them
(zid, cf, cn), the clearing = `opinv` of f; the attacker side joins by `to` = f (`opatk` pc against `opsurv` pcs). Not observed: the SendAssassin
arrival (read the order rows), the per-agent assignment (`opag` is the offered top, the pick is vanilla's random), a Guarantee of Safety cancel
apart from `opatk` cancel with ic > 0.



## Trade rows (rules/trade.py; the Spice shortfall, always on; nothing reads them)

One decision chain per faction and tax; `f` is the faction, `to` the partner. Sparse: a row on a decision or an outcome.

| row | when | fields |
|---|---|---|
| `tneed` | the need appears for a tax (`act` set), or ends (`act` clear: covered, paid or out of the window) | amt (conservative gap), gc (credible gap), rem (s to the tax), stk, cost |
| `tcand` | once per tax, per partner considered | sp / cp (partner Spice and tax), acc% (acceptance estimate x100), ask |
| `tdec` | the decision changes (act offer / none) | why: offer `tax`; none `wait` (credible harvest covers it, tax not close) `tries` `nopartner` `dear` `nogive`; to, amt, gc, rem, ask |
| `tsend` | every executor attempt past the argument check (`rules/trade.py` `aimod_texec`) | r = code: >= 0 EReason index (1 Success = sent), -2 busy, -3 foreign draft, -4 no draft, -5 item count, -6 weights, -7 not tradable, -8 treaty not unlocked; gv / gq give, aq ask, ot offer id (join to `dsend` / `dans`), sw / rw engine weights, stl settled / refused / pending / `-` |
| `tsettle` | a pending offer (human partner) ended | r settled / refused, d Spice gained |
| `tpay` | the contract's pay history grew | ok 1 paid, n entries, sent offers this tax |
| `tin` | a mod faction refused an incoming offer through the engine | from, act refuse, why tax / reserve, gb / ga gap before / after, rem, ps Spice we would pay, pi Influence |

## Research and construction rows (rules/research.py, rules/econ.py; observer only; read by tools/econjoin.py)

`rdev` `start` / `done` (f, dev, q, pk, req, cost / dur% or st%) and `cut` (f, dev, by, hit 1 researching / 2 queued, prog% progress lost, q, pk, req). `bstart` (f, s, k, d) and `bdone` (f, s, k): `bdone` is the activation of a building (`onFinishConstruction`, one wrapper covers `BaseBuilding` / `Building` / `Refinery`). Both are decided by the engine; no row re-runs a decision. `econ`, `snap`, `vheg`, `gfx`, `cnr` are read as they are. Volume: one row per research / construction event (tens per match).
