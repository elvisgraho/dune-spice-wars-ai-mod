# AI design policy

Use this guide when changing how a faction plays. The aim is to win a skirmish against an opponent
who adapts. Judge a change by what the faction gains, what it spends and what it leaves exposed.
A successful order, a higher score or fewer retreats can each accompany a worse result.

**How to read this file.** Sections 1–2 and 6–7 guide design. Sections 3–5 describe the current
implementation and identify gaps. The code defines tuning and engine behavior. Preserve explicit
player choices when changing heuristics. See [current work](../progress.md) for open checks,
[engine facts](REVERSING.md) for hook details and [match evidence](TESTBED.md) for measurement.
Paths below are relative to [tools/rules](../tools/rules/) unless specified.

## 1. Principles

1. **Find the first failed decision.** Trace one opportunity from eligibility through selection,
   assignment, accepted action, arrival, result and recovery. A press with no order needs a different
   fix from an army that arrived too late. Identify a competing explanation and the observation
   that would distinguish the two.
2. **Compare feasible alternatives.** Include continuing the current plan, waiting for a specific
   dependency and spending the same resources elsewhere. Consider time to benefit, value retained,
   losses, exposed territory and the opponent's next opportunity. A safe action that arrives after
   the deadline cannot solve the threat.
3. **Keep the same facts across decisions.** Share visibility, ownership, ETA, threat, cover,
   supply and value calculations. State the question and horizon at each call site. A reserve that
   can reach a village by the end of occupation may still miss the initial fight.
4. **Commit while the premise holds.** Name the desired result, who can act, the next observable
   progress and the conditions for release. Recheck on material change and bound stalled waits.
   Repeatedly writing a command or renewing a claim is no evidence of progress.
5. **Resolve actual conflicts.** Protect the main base and the force needed to hold home. Allow
   independent tasks when they do not compete for those armies, resources or deadlines. When
   a village cannot be saved, compare extraction, a counterattack and defending the next position.
6. **Fix the producer of a bad decision.** Correct an impossible candidate, stale fact or missing
   transition before adding another veto, multiplier, timer or command writer. Prefer a local
   correction in the existing owner. Generalize only when several callers need the same fact.

### Settled decisions

Decided on live evidence between 2026-12-15 and 2026-12-17. Reopen one only with a new log that contradicts the
evidence named here; each was changed back and forth before it settled.

- **No behavior switches** (user, 12-16). A change is the behavior, a live match judges it, git reverts it. Only
  `VANILLA_FACTIONS` stays as configuration (`4aaae99` folded the 20-odd `BC_*` / `WORM_*` / `GOALS_*` switches).
- **Hegemony finish** is the listed tax steps, then a rate of 1000 per 25 days; no observed-rate window. The window rate
  read the opening's jumps (el 32 vs real 86 at g1030) and stepped when its baseline rotated; a replay over 16
  archives gave MAE 0.25-0.33 at 17-25k against 0.55-1.28 (`caf21e9`, after `73ccef3` added it an hour earlier).
- **A sitting hegemony leader at the late top keeps the role** whatever the rate ETAs say, and accelerate needs our own
  finish no later than the leader's (`SELF_RACE` 1.0; an unknown own finish never races). Killplan `0a798807` flipped
  accelerate / intervene six times and sent the leader two peaces; `125641`, `132825`, `134810` show one `vplan`
  transition per faction and no accelerate.
- **One reach for the campaign: max(Pm, M).** Muster entry, exit and go read the same reach against the go bar; a
  separate exit bar left a dead band where a muster could neither go nor leave (`050843`, `d5ed795` -> `d06315d`).
- **The base outranks the village.** Leader-village presses yield to a live campaign past attrition; only armies the
  arrival gate refuses, or the spare ones (§5b "Spare armies"), take a leader village (user). The strike mass bar scales with the base's remaining life
  (damage ~ N^2, REVERSING), so do not retune it as a flat ratio.
- **One owner per army per order stage.** spos stamps its step and micro yields; the Flee Move owner ends at arrival;
  the leash owns its occupier. A conflict is fixed in the owner, never with another command writer.
- **Dead armies and structures are handled at the producer**: `hbad` / `heal-dead` are gone, the slot test of heal,
  Resupply, strand and muster destinations replaced them. `noRender3d` is gone (no speed gain, it caused the memory
  growth: +1860..2456 MB per game hour, now +175).
- **No gate on assassination at peace**: `build_order_war` asks only for ArmyFight / ArmySiege. The loop it fixed
  (745 cancels, `053641`) is gone; the peace case itself has not been seen live.

## 2. Decision layers

| Decision | Owner | Boundary |
|---|---|---|
| Which win is imminent and how should we respond? | `bkill.py`, `victory.py` | Identify a route, opponent and deadline. Check what actually changes the plan level. |
| What should spare force do? | `strat.py`, Annex scoring, raid, hunt and defense rules | Identify an actionable target and the resources available after home needs. |
| Who goes and when? | Order pickers, `tasks.py`, rally and `bkcamp/` | Check eligibility, claims, route, supply, arrival and release. |
| What should an army do now? | Engine order phases, micro, retreat, strike and worm handlers | Respect the mission, handle local danger, yield control on recovery. |
| What can we afford next? | Economy, building, recruitment, doctrine and operations rules | Account for stock, income, commitments, legal options and opportunity cost. |

Keep external goals at the strategic boundary. The game must continue without a provider.
A recommendation, forecast or log row has no authority unless an identified consumer acts on it.

## 3. World model

### 3a. Intel and force

- Use `intel.py` and `world.py` for hostile armies. Respect faction sight, detection and ageing
  sightings. A seen boarding point is available to memory. A hidden landing point is not.
  Do not feed spectator rows, another faction's private information or testbed macros into play.
  Existing vanilla readers can have wider knowledge. Check the actual reader before claiming parity.
- Keep neutral raiders targeting us distinct from nearby raiders fighting someone else. Use
  surveyed cover, siege state and the appropriate owner estimate. Resolve turret silencing inside
  `aimod_cover`. Count a battery once. Underworld HQs on hostile land do not make a safe home.
- `aimod_pw` reads current combat stats, including life. Avoid a second blanket health penalty.
  Use `travel.py` and the trip budget for availability. Check actual supply to reach, fight and
  recover, including hostile terrain, transport prerequisites and a fallback if a ride fails.
  Low supply can limit participation without reducing current damage.
- `forecast.py` has **two different friendly-force contracts**. With null units it scans by ETA
  and excludes distant military commitments. With an explicit array it counts those armies in
  full regardless of ETA. In both paths the time horizon affects enemy reach. Neither path proves
  that the chosen army group will arrive together. Do not silently change the array contract for
  every caller to fix a single use.
- Separate committed, available and present strength. If timing matters, compare unique army IDs
  at first contact and at the objective deadline. Exclude incompatible commitments, account for
  travel and distinguish support that could join from support that was ordered. Compare the estimate
  with actual arrivals before tuning ratios. Count coalition help once. Use the raw enemy side
  when allies already appear in the friendly sum.
- Read `fco`, `fct` and `fct_raw` immediately after their forecast. A later call can overwrite
  them. `FC_NONE` also serves as a fallback. Check missing sides and traps before interpreting
  a large ratio as overwhelming strength.

### 3b. Diplomacy goals

Use live relationships and the action's legality checks. Revalidate on war, truce, defeat,
ownership change or coalition change. Protect coalition partners from incidental border wars.
Consider the cost of abandoning a nearly completed occupation, peace grace periods, Influence
and the actual threat to the faction. See `peace.py`, `dmz.py`, `tension.py`, `bkill.py` and `pairs.py`.
A scenario roleplay ban (`forbidDeclaration`, `roleplay.py`) sits ahead of every war ask: the pair decision's `war()` (all kinds,
base-kill war included) and the order-completion war check it right after the partner skip, before plan / bought / reserve / wake
and the engine call, so a banned war logs `rpblk` (throttled per pair and writer), sets no wake record and the order ends as
refused; truce and force-peace offers are untouched. The ban reads one runtime table (`rptab`, `roleplay.py`: per faction
the entries {victim kind, until, src}). The first lookup, adviser update or pair pass seeds the scenario entries through
`aimod_rpon`, so even an early order checks them. It logs `rpoff` once for
each that lapses, and `aimod_rpadv` replaces a faction's whole `adv` list (the adviser's), refusing a victim that already has a
`scn` entry (`scoped`: an adviser cannot shorten or remove a player restriction) or an invalid one (`rule`). With no scenario
rule and no adviser entry the table is empty and the ban is false everywhere. The steering sidecar (`tools/steer`) is the only
adviser writer: its op `rules` edits the faction's adviser list through the goals file (one complete list per update,
bound to the `baseRevision` of the digest it chose from), never a scenario rule. It adds, re-dates or removes bans on alive
other factions with an absolute `until` after its observation time (or the whole match), counts every changed rule against
a rule budget inside the global edit budget, and publishes nothing when the adviser list is and stays empty.
The goals reader (`rules/goals.py`) takes op `rules` (v 2; a v1 capture update stays valid) through the same stale / duplicate /
match / faction / expiry / observed checks as a capture update, requires `baseRevision` (an integer >= 0, not behind the slot's
last accepted revision: `base` / `stale`) and a list in `rules`, then hands the list untouched to `aimod_rpadv`, whose reject
(`rule`, `scoped`) is the ack's why. The file keeps one update per faction and slot (`goal` for set / clear, `rules`), the
revision counter is one per faction, and staleness is judged per slot: a rules update never touches the capture goal and a
capture update never touches the adviser table. An `rpblk` row carries the entry's `by` (`scn` / `adv`), `until` and, for a
scenario entry, its `rule`.

The shared goal reader rejects both slots for a vanilla faction. Once an order identifies a peace target, its
callback receives `Invalid` unless the declaration succeeds. This prevents a second declaration if the first
call throws. An interrupted trade answer also returns `Invalid` without replaying the transaction.

Producers propose, one local decision acts (`pairs.py`). `dmz` (truce break over border villages or an enclave),
`pguard` (truce break over our next Annex), `bkprop` (war on the leader, the coalition pact) and `fpeace` (force
peace over a conceded structure) only write proposals per directed pair, with their own ability, strength and
protection checks unchanged. `aimod_pdec` runs after all of them, takes each other living faction once per pass and
makes at most one engine call per pair, in priority bk war > coalition pact > force peace > pguard war > dmz war. The
stance (`aimod_pstance`: the leader our response targets, a coalition member (publicly at war with the leader our response names, or a pact we offered against it; the member's own plan level is its private decision and is not read), a siege we hold on the pair) is the one
reading the peace gate also uses for an incoming offer: a partner is never a war target, the leader gets no truce or
force offer, a war is not declared within `PD_HOLD` s of our own offer to the pair, a coalition pact is not offered while theirs waits in our requests (the gate answers it), and the gate confirms a member's
pact only when it is exactly one `ImproveRelations` on each side and nothing else (anything else gets vanilla's value
judgement and its upkeep-trait refusal; the gate marks its response consumed before the confirm / refuse call). A war on a faction other than the leader our response targets (intervene / disrupt / deny) waits, `pdec` act wait why `plan`, for dmz, pguard and the order war (the plan's own war does not ask; there is no exception for the leader's ally or tributary: neither moves strength to the leader in the engine, and a war on an ally is refused by the engine itself, docs/REVERSING.md "Alliance and tribute"). A kept peace is broken only when its purpose is over or a base-kill war on the leader needs it: a ForcePeace we bought holds against dmz / pguard / order wars while the structure it saved is ours (`pdec` act wait why `bought`), and a coalition pact we offered keeps its member a partner while our victory decision still targets the leader it was against. Vanilla's own war declaration on a new order against a peace target (`AIOrders.addOrder`'s completion closure) goes through the same decision (`pdec` why `order`): a refused one ends the order at once instead of stalling at a partner's village. Only war actions (ArmyFight / ArmySiege) ask: a Move, Investigate* or SendAssassin order at a peace partner completes with no war and no refusal (assassination needs no war; `rules/pairs.py` `build_order_nowar` turns the closure's own declareWar into a no-op for them). `Trading.doTrade` offers still start on their own (the engine serializes them with ours, the gate answers them; docs/REVERSING.md voluntary writers). A refusal is not retried: it is recorded with its reason and the pair waits
for it to change (grace periods: the remaining legal window from `HDiplomacy.getRemaining*GracePeriod`, which the engine reads rounded down, so the wake adds one step (a day from 2 days up, else a tenth) and never ends early; missing
Influence: growth by `PD_FUNDS` (a fallback: a pact or ForcePeace offer is not sent below the engine's whole price, treaty cost + force cost, `pairs._pact_quote`, read afresh each pass, `pdec` act wait why `quote`); UnitsInEnemyTerritory: no timer, the engine's own test `checkDeclareWar` makes (any army of ours, militia and transported included, in a zone the victim owns) is read in the pair pass (`_armies_hold`, map `pa0`, `pdec` act wait why `armies` while it holds) and the war is asked again the pass after the last army left; a sent offer: its answer window). A faction reads only public state and its own maps,
never another faction's proposals or wake records.

An attack on a faction at Peace (a truce, tribute) is treason and changes the status outside the pair decision, so no producer of ours or vanilla's may put such a faction's armies or structures in a fight target. Vanilla's Defense (`checkStructures`) builds its enemy group from every army near the attacked structure that is not a team ally, truce partners included; `rules/army.py` `build_defense_truce` drops an army whose owner is at Peace with the defender, and `build_peace_targets` does the same for addOrder's Defense worm test and for the Action-phase `isEnemy` of an ArmyFight order (row `dtru`, field `src` names the site). A war on a partner is declared only by `aimod_pdec`. The same rule is enforced at the order itself, for every hostile `doAction` (ArmyFight / ArmySiege / ArmySiegeSietch), by the target's diplomatic owner (`Entity.get_diplomaticOwner`: a village's owner, a neutral sietch's Fremen player, a militia's village owner, nobody for Marauders and neutral villages): not at war with us means the command is not sent. Sites: `commands._do_on` (every rule of ours: focus, release, strike, bkcamp muster / raze, memory), micro's Attack site (`micro._treason_pre`), `checkActionOrder`'s three doAction calls (`army.build_treason_action`) and the order-completion wrapper for an ownerless target (`pairs.build_order_war`). The refusal is a `dact` row with `why treason` or a `dtru` row (src `micro`, `doact`, `order`). `checkActionOrder`'s entry (`army._treason_order_end`) also ends such an order with `AIOrder.stop(Cancel)` (`dtru` src `orderend`), so its armies return to the pool that pass; the base-kill muster / raze skip or release an army whose target's owner is not at war (`bcmem` why `treason`); strike and focus drop on a refused send by their own rules. A new peace (ForcePeace, truce) therefore stops every hostile order on that faction at its next send, not at vanilla's next termination pass.

**Own base under a coalition** (user: "when my base is attacked by both factions ... standing still can bring me to a loss";
killplan 211827: Fremen, Harkonnen and Smugglers made peace among themselves at g1080 and razed Atreides' Arrakeen from g1530
to g2316; Atreides sent no `dsend`, no `pdec`, no offer all match). Causes: vanilla's offer initiation is retired for mod factions
(`_no_start`) and the vanilla AI never forces (`nextPossibleForceTreaty` is never read), the only pact producers were the coalition pact for
our own plan's members and our last-resort `aimod_fpeace` only
covered a conceded village (`aimod_defend` never calls a main base hopeless), so a besieged main base proposed nothing; the
members' peace gate refused every offer of the leader our response names; Atreides' Influence (50-122 over g1530-1800) was
below the forced price (~135) and a council ballot took 106 of it at g1800. Design (`rules/peace.py`, `rules/pairs.py`):
- Trigger: one of our structures that is our MAIN BASE has an at-war besieger (`structure.siege.besiegingFaction`, the engine's
  public siege record; no read of a member's plan). Of the besiegers (never FP_SKIP: Fremen break treaties free), the one with
  the cheapest pact quote (`pairs._pact_quote`; a gap under 1 Influence is a tie) and, on a tie, the farthest real finish
  (`bkd`: least likely to win itself) is the pick. `aimod_fpeace` writes PK_BREAK for it (a Normal pact offer, priority after
  the coalition pact, before ForcePeace); a force-capable faction (attribute Allow_PeaceForce, Jessica) whose Normal offer went
  unanswered for PD_HOLD s writes PK_FORCE (unrefusable, quote + 100) instead; while a Normal offer is young it writes nothing.
- Influence first: the proposal's whole price is kept in map `brsv` (BREAK_RESERVE, rewritten each pass), which
  `council.inf_reserve` reads with the council and war-chest reserves, so the council ballot (vanilla's ballots are dropped
  until the paid part fits), the Annex floor, trades and wars other than the plan's wait behind it. The one ballot spared by
  that trim is the Diplomatic Congresses one: its winner is forced into peace with every faction it is at war with (REVERSING),
  which beats one pact, and the vanilla ballot of the leader is its own vote.
- The members' side: the gate still refuses the leader's offers, except the exact pact (one ImproveRelations a side, no
  resources, no agents) when all hold: we hold no siege on it (`psh`: a started base attack is finished, GENERAL "Kill vs
  keep"), another faction is still publicly at war with it (the coalition goes on without us) and its real finish (`bkd`) is
  farther than PEEL_ETA days (= ETA_Q; with no estimate it counts as a threat) and it holds less than `LATE_HEG` x `LATE_KEEP` (18k) hegemony: past that
  the leader is in position and no member leaves a live push on it, whatever days the forecast reads (killplan 20261218-000633: Smugglers took
  Atreides' pact g1371, Harkonnen g2201 at 22.6k, Atreides won g3698 a real 49 days later against a read 105). A member that sieges it, or a leader about to win
  by days, is refused as before; peace for the leader against a siege a member holds comes only from the forced pact or the
  Congress, never from a purchase. The war on the leader the plan names (`PK_BKWAR`) keeps first call and is not touched.
- Bribes (engine: ImproveRelations flags 20 allow resources in the bundle): not built. A pact bundled with Solari or Spice is
  never confirmed on the leader path (exact pact only), so a payment cannot buy a siege off; a member that gains from peace
  accepts the plain pact.

Vanilla resource offers give at most their own intended quantity (`rules/offercap.py`). `Trading.doTrade` computes
`min(ceil(requestedWeight / unitWeight), ceil(0.5 x stock))` (Spice also stops at the next contract's cost within 10
days) per offered resource and gates on it, but vanilla passes the whole stock to `addResource`; the wrapper passes the
computed amount. Everything else about vanilla offers and their acceptance (weights only, shortage-blind, treaties
valued at their trade value) stays the baseline; no rule may offer more than this cap. The dated
Spice shortfall needs no rule of its own: vanilla already guards the Spice tax on both sides (the offer's contract
window above; an accepted Spice ask is refused when production until the next contract cannot cover it), and the cap closes the whole-stock give that bypassed the first. Do not add a second tax estimate to trades.

**Trade funding** (`rules/dipobs.py` `_leader_gate`, wrappers of `sendTrade` and `confirmTrade`; REVERSING "Trade valuation"):
vanilla's acceptance reads weights only and its offers read the partner's shortage, never who the partner is in the race.
A faction whose victory response (`vobj`) is intervene, disrupt or deny on a leader (`vtgt`) does not send an offer to
that leader (the send returns `CannotProposeToFaction`, nothing leaves the stock) and answers an offer from it with the
vanilla refusal when the deal gives the leader what its nearest finish (`bkrt`) needs: Spice and Influence on a Hegemony
route (the tax pays +1000; Influence buys the peaceful Annex), Influence on the Governor route (votes and charter
clicks), Solari on a CHOAM route (shares). Any quantity counts. The one exception is our own dated deficit: what we get
includes Spice while our next Spice contract falls due within 10 days and our Spice stock is under its cost (the
shortage vanilla's own contract guard reads); then the deal stands and the `dlead` row says so. Nothing else we receive
is a deficit by a reading the mod has. A deal that carries a treaty (the peace bundles of `rules/peace.py`) is outside
the rule, a faction whose response is lead, accelerate or none, a human and a `VANILLA_FACTIONS` faction too. The deal
is not otherwise priced: Plascrete, Intel, Water and the leader's other resources flow as before. The offer cap and the
peace bundles are untouched.

## 4. Plans, ratios and triggers

A mission may span several engine orders. Direct campaign commands can also have no engine order.
Reuse the existing order, target and claim maps. Add persistent state only for facts that must
survive across decisions, with a clear owner, lifetime and cleanup path.

| Situation | Decision |
|---|---|
| Choosing a target | Check action, owner, affordability, route and available force. If the best candidate is blocked, compare the next feasible choice with a bounded wait. |
| Assigning armies | Keep an assigned member in its own mission's accounting. Remove it from competing budgets. Verify that an order was actually created. |
| Travelling | Recheck arrival against enemy relief and the deadline. Reinforce only if help can change the outcome. |
| In contact | Compare finishing, screening, splitting, retreating and the cost of leaving. Use remaining occupation time and the units actually fighting. |
| Interrupted | Retain recoverable intent. Resume only if the target, owner, order phase, route and deadline still fit. |
| Stalled or finished | Release obsolete state. Record the cause and retry when it changes. Give persistent failures bounded backoff scoped to faction, action and target. |

Entry and continuation can use different margins because changing course costs time and position.
Require a reason for a reversal. A timer can request reassessment or end a stale reservation.
Its expiry alone establishes neither safety nor defeat. Tune the named constants in their owning
module or `thresholds.py` only after identifying which gate produced the observed result.

## 5. Priority and ownership

**Public reads only (coalition and peace gate).** A coalition partner is a faction publicly at war with the leader our plan names (`State.areAtWar`), for the stance, for the truce offer (`bkill`, no read of the partner's `bkv`) and for the pact record `ppt`, which now ends as soon as the partner is no longer at war with that leader (a stale alignment: it may have made peace). The peace gate (`peace.py`): a pure Guarantee of Safety (`AssassinationTreaty`, it ends an assassination attempt, sets no war status and cancels no order) is not this gate's: vanilla judges it; only exactly one `ImproveRelations` on each side with no resources or agents is the coalition pact (it sits on both term lists and counts once: row `nt` is the larger side); a besieged structure of ours (stance side record `pbs`) lets even the leader's offer through to vanilla's judgement before the leader refusal applies; a `ForcePeace` offer is confirmed by the engine in `proposeTrade` before the gate sees it (no voluntary decision, nothing to answer).

### Task claims

Engine order priority, mod claim priority and strategic value are separate. A high score can
justify proposing an action. It cannot grant permission to move another mission's army.

- `tasks.py` refreshes claims from orders. `common._claimed` checks priority, expiry and the
  campaign capture owner on a tie. A tie protects a live owned capture. Do not assume every
  other equal-priority claim has identity. Consult `P_*` and picker request constants in
  `thresholds.py` separately. Main-base defense outranks direct raze, then contest, capture,
  rally, ordinary defense, walking siege, chase, heal and idle.
- **March membership** (`bkstate.MARCH_GO` / `MARCH_BASE`, rows `bcmem`). An army is a protected marcher only when its own
  faction's go accepted its departure: go.py's approach Move that returned Success, or an army already standing at the
  approach / strike point or in the wave (`_march_admit`, an explicit admission; raze.py admits a wave member at its accepted
  send, its column wait or its running siege). A refused Move releases (`bcmem` loss `rejected`) and is sent again. The record
  is bound to the army's faction, the exact base and the base's go (phase 2, same `bcgo` time) and holds only while that base is
  still an active main base (`Structure.get_isActiveMainBase`: state Dead ends it; the last base's kill leaves no campaign pass to
  release it): the go's own lifetime is its only bound, so no timer exists. Never marked: the staging radius, recent claims (`bcmc`), allies, refilling armies.
  A member is claimed at `P_RAZE` (the assault's) by the ring and approach renewals (`_claim_member march=`; the member.py
  ownership test `_ours_claimed` accepts it too); ordinary rallies and the muster stay at `P_RALLY`. `_claimed` reads the
  record as a live `P_RAZE` hold whatever the claim stamp says, so both hunt passes (`aimod_free`), the Defense / siege pick
  filters (heal/picks.py), rally's `aimod_claim`, the join's candidate loop and the forecast's mission test
  (`aimod_mission`) never count or take a marcher for a village rescue (a rebellion included); `_rallying` never reads a
  member as a rally walk. Own main-base Defense (`P_MAINBASE` 100) and every emergency owner (rotation, operation-zone exit,
  fight retreat, worm escape) outrank it: the owner takes the unit at once and `_march_sweep` / the dispatch skip delete
  Own main-base Defense (the vanilla query at priority >= 10) takes a marcher unless it cannot get home before the base falls:
  `bkstate.own_base_sample` (every member pass, maps `bcol` `bcot` `bco0` `bcot0` `bcor`) keeps the base's life ratio and its
  loss rate since the drop began (a base heals only outside combat, REVERSING "Base regen window", so a drop is damage taken;
  a sample that does not drop clears the rate), and `home_late` drops the marcher from that pick when its `aimod_rlen` walk
  over `CONTEST_SPD` exceeds life / rate (sample under `CLAIM_TTL` old). No observed loss: Defense keeps first call. The
  marcher stays on the attack, `bcmem` act `keep` why `late` (home, fall in s).
  the record (`bcmem` act `loss`, why emergency / flee / worm / hold / busy / dying / starved / claim / crossing). The
  campaign's own ends are `release` (why base, target, peace, go). The sweep runs every member pass in every phase. A
  released army rejoins only through the next accepted send, and in the same go only when `_arrive_gate` (the route's supply
  projection) still passes (`MARCH_OUT`). While marching, the approach gate is the withdrawal floor (`LIFE_CRIT`,
  `DR_HOLD_SUP`), not the dispatch's refill gate. Nothing offline says who should march: tests check ownership, stale
  A marcher in the campaign's own en-route strike (`strike.py` pass 3, map `strc`) keeps its membership: go.py's march loop and raze.py's wave loop skip it (no send, no
  release) and the strike hands the march back when it ends (killplan 20261218-005819 g1304: the gate read the strike as `hold`, released all 11
  marchers and the strike, which recruits members only, ended `owner` a second later). The strike's H is the local force (threat within LOCAL of the
  target plus cover), not the one army in sight: 393k there was the 387k group the column met 40 s later. The arrival projection's credit for our
  land (`ndland`, a straight distance) is scaled by the route's detour (route length / straight distance, `route` callers only): Smugglers' zone
  route ran 1.3 x the line, so 135 max supply passed the gate and starved 222 from the base (23 `starved` losses, Fremen + Smugglers). The muster's village gate (`muster.py`, army to our capture / the partner's foothold, `BC_VIL_ARR`) credits the village's distance to our land the same way: one helper (`shared._detour`) serves both.
  cleanup and refused sends only. Live check: rows `bcmem` act `admit` per army at the departure, `claimx` for a rescue
  that found only marchers, a rebellion during the approach and during base damage with and without spare armies.
  **Own-base fight hold** (`heal/retreat.py` `_rt_homehold`): a fight where one of our armies stands on a main-base Defense (priority >= 10), or a
  main-base Defense of ours defends a structure within `FLEE_R` of it, is held at RETREAT + 0.01 whatever the balance (row `stay` why `home`),
  except a deliberate 0 (recall, disengage). `retreat-all` lets a lost fight of stragglers cancel the order of the armies walking in (killplan
  211827: 36 of 43 Atreides Defense orders died to `unitMicroManagement` 0.5-2 s after their start while the base fell 100 -> 32%). A defender at
  its own base fights and wears the ring down (the kill rate falls with the square of the attackers' number).
- Check the claim result before recording membership, stopping an order or issuing a competing
  command. Recheck live membership when control can change between selection and dispatch.
  Use live order groups and the structure's siege component. `Unit.aiOrder` can be empty on a
  participating army. A second listing alone does not establish a conflicting command.
- Before Action, removing one army can cancel the group. Check `orders.py` for the precise
  Military exceptions. Rally protects grouped orders. Preserve unit paths, abilities and the
  remaining order when extracting a member. Verify the fate of the siblings, including those
  that never moved.
- Use `commands._move_to`, `_do_on` and `_order_change` for their respective actions. A claim
  grants authority. An accepted command establishes a movement hold. Neither proves arrival.
  Record release on retreat, emergency heal, extraction or reassignment. Verify that a stale
  muster cannot reclaim the withdrawing member.
- For suspected interference, correlate stable army ID, order ID, phase, writer, target,
  result and game time. Inspect `claimx`, `ownrel`, `dstop` and `dact` with the order trace.
  Check which vanilla callers are instrumented. Count interrupted missions and time lost.
- An order vanilla cancels in Waiting is not re-issued while the cause holds. Every Patrol or Resupply
  issuer skips a destination with no free cell beside it for the army (`common._slot_test`, army's own
  position, n = the order's armies): rally takes no such structure as its gather point; heal keys, strand, rsguard, muster and the Resupply wrappers likewise. The discovery gate refuses a trip when
  `findPositions` beside the event returns null (`disc` act `noslot`), so no order is made.

- Annex payment and cancel (engine, choamcouncil `003120` analysis, build 1062b2c). The Authority is charged when the occupation action
  STARTS (`SiegeComponent.implStartOccupationAction` -> `Faction.useResources`), not at the order or at Action: from then on the
  structure's `occupationAction` is non-null with the cost in its `sunkCost`. `AIOrder.stop` (drain, micro's fight retreat, any cancel)
  only ends each army's ArmySiege action; it does not stop the occupation. With no army of ours in `Siege_Occupation_Distance` (20) the
  progress falls by 1 / `Siege_Occupation_Retake_Days` (1 day = 30 s) per game second, and once it is <= 0 the next pass calls
  `endOccupation(null)` -> `stopOccupationAction(cancel = true)` -> `addResources(sunkCost)`: the WHOLE cost (Authority has no
  `noRefund` line) comes back after the armies leave, whatever the progress reached. So a cancel never costs the Authority, only the
  progress made, the armies' health and the time; the order's Authority is lost only when the capture finishes (it then bought the
  village). Both readings the analysis called a lost Annex were not: Harkonnen's Gdak Annex (paid ~g1640, cost 229) finished at about
  the cancel second (Gdak Harkonnen's by g1695, hegemony 22600 -> 23400), the retreat only ended the armies' action as it completed;
  Atreides' Tuo-Al'mah Annex never started (`sfire` `pr` 0 / `oc` 0 to the cancel, no refund, no hegemony), its Authority fall
  g1840-1860 (222 -> 28) was another spend (cause not in the log; the hero rebuild at g1838 took 1000 Solari, not Authority).
  Consequences: no rule holds a paid Annex against drain's or micro's cancel (refund is whole; drain already spares a capture past
  `DRAIN_PR`); the lever against a lost fight is the launch strength test (a neutral village beside an enemy village is guarded by
  that village's armies: Gdak's `sact` `fta` 231k from Ey-ron was read at Action, not at the launch), not the cancel. `apay` rows
  (docs/LOG-CONTRACT.md) mark the payment second (`why paid`, within TASK_T) and a stop of a paid capture with its refundable amount.

### 5a. Faction goals and field decisions

**Defense and relief.** Check the race to finish occupation against defenders' arrival, airfields,
turret coverage and the cost of abandoning other work. `world.py`, `heal/picks.py` and `rally.py`
share the defense assessment. Distinguish a main base, a recoverable village, a minor raid and a
hopeless defense. Check the actual group sent after a forecast passes. A rally timeout can still
send a scattered group. Reopen a concession on changed conditions.

**Operation zones.** `opzone.py`: an army under Toxic Vapors or Orbital Strike leaves for the nearest operation-free neighbour
zone when walking out saves at least `OPZ_GAIN` of its life, unless it is capturing a structure and the capture completes
(life at the end above `OPZ_END_LIFE`) before the operation kills it or ends. An army another rule owns (rotation, worm flee,
en-route strike, base-kill campaign) is never moved by it: that owner decides. Emergency owners (rotation, this exit) share one
hold record (`common._emerg_set` / `_emerg_held`, maps `emu` / `emb`): micro, `aimod_striking`, strike's march and every
claim / pick (`_claimed`) read it, so a new emergency owner writes the record and touches no reader. Judge by `opz` rows (TESTBED).

**Cease Fire on a siege target.** `cfire.py`: when Cease Fire (`TCeaseFire`, Atreides, 90 s) makes the target of a running siege order unattackable, the order waits (the closure's cancel is skipped, the capture gauge pauses and keeps its progress) if the block ends within `CF_WAIT_T` s (`CF_WAIT_ACT`, a full block, when the order is in Action: the armies stand at the village and the 198+ s siege would start over); a longer block lets vanilla's cancel release the armies and the planner picks the best other target (annex scoring drops untargetable structures). The order stays the only owner while it waits; no army is moved by this rule. Row `cfire`. A fresh cast leaves about 90 s, so the rule waits only for the tail of a block: a Cease Fire on a siege in Action still releases the armies. Other Action cancels of a siege are lost fights (the fight retreat, the press drop `weak` of `strat.py`, `drain`, the owner's Peace); no rule changes them, because each judges a battle already running at the village.

**Annex that cannot pay or start (`astall`).** `annex/stall.py`: the Annex cost is paid when the capture starts, and the order's Action ignores a refused start, so an Annex order whose target became another faction's village (a Peaceful Annexation: the price rises by the enemy-village factor and term, 205 -> about 295 Authority at Aldalus, over a stock of 243-283) stood 297 s at `pr` 0, and `ares` counted it as still owing its price, blocking every other Annex. Every ASTALL_CHECK s an Annex order in Action whose capture has not started is stalled while (price) another faction owns the village and the stock is below its cost, or (idle) we occupy it, no militia stands and no action runs; ASTALL_T s of an unbroken stall cancels it (armies back to the planner, no lost-siege memory; vanilla and `ares` refuse the Annex again until the stock covers it). A running capture is never touched, and a siege on the leader's village that progresses stays (user: killing the base on the first try is rare, so territory sieges are a real option; only a siege that cannot progress is called off). Neutral targets are cancelled only on the idle test. Row `astall`.

**Hunts and raids.** In `hunt/`, `leash.py`, `strike.py` and `raid.py`, preserve sight, home
exposure and return supply checks. Every siege launch (raid, both siege-join filters) passes vanilla's siege
supply check through the one `aimod_vsupc` / `aimod_vsup` measure, which prices the engine's real path zone by zone (`world._vsup_walk`: `PathGrid.getFullPath` run synchronously + the army's `getSupplyChanges` / `getSpeed` per zone, memo per target `VSUP_WALK_T`; the straight leg x `SUP_U` x `VSUP_PATH` only when no path can be read), a held free Supply Drop credited only where the engine's `sdrop-trip` lifts the read (target beyond maxSupplyDistZones; the
measure models that, no launch skips it) and an army beyond AI_Army_MaxDistNoRally priced from our land's edge (the order rallies there),
and a refused worm ride stops being assumed at once (`wfree` removed).
Compare chasing a wounded enemy with completing an occupation.
Neutral raiders may be fighting a rival. For raids, account for loot and refill, devastation,
future Annex cost, faction traits and protected expansion targets. A Liberate creates a neutral
buffer with a recovery window. Ownership requires a later capture. The first strike pass ends at
Action, when the capture leash (`spos.py`, `capl`) takes over the occupiers. Count only accepted
attacks toward a strike. A refused retry releases the army. End a campaign strike when its
base changes, and drop targets in transport from strikes and cached focus fire.
An occupier the capture leash walks back from a chase belongs to the leash until it reaches its
point (`clt`/`clx`/`cly`, tested by `micro.flee_owned`); micro's attack yields by that test, not by a
shared clock. Holding the village outranks a fight with a runner outside the occupation range.
A siege army spos stepped out of a covering gun's reach belongs to spos while its order lives (`spt`/`spg`, tested by
`micro.spos_owned`): micro's Reposition and attack on another structure (a covering battery) wait; a fight with an army
and the siege of the target itself go on. Staying out of the guns outranks micro's walk to the nearest point of the village.

**Expansion and target value.** Follow `annex/`, `siege.py`, `join.py`, `gather.py`, `spos.py`,
`drain.py` and `release.py` from candidate to occupation. Preserve the value of spice access,
bunker pairs, special regions, Fremen desert closure and a usable foothold. Value the actual
action. Check Authority, scout and reserve waits, affordability of alternatives, occupation
duration, militia, reinforcement and the cost of leaving a keeper. Verify ownership after success.

**Combat and recovery.** A fight against neutral armies (Militia, Rebels, Renegades, raiders) is judged by `heal/retreat.py` on the
neutral armies actually fighting within `FLEE_R` of the centroid, because vanilla's warzone balance counts none (raw 1.0): when
our power there is at or under `RETREAT` x theirs the balance is 0 whatever order the armies are on (mission, Defense, campaign; log
act `neutral`), so they leave before vanilla's Resupply pull at ~5% life; a stronger side keeps the old holds and finishes the fight.
Micro's fight retreat owns an army on an accepted Flee Move until it reaches the
point (`micro.flee_owned`: maps `fmt`/`fmx`/`fmy`, within `FLEE_ARRIVE_R`, at most `FLEE_OWN_MAX` s): another fight's
Attack (attack-resend) and the en-route strike (including its stop move) leave it alone.
A Flee point the army already stands at (within `FLEE_ARRIVE_R`) is no retreat: the Flee site skips it (`fskip`), so the fight goes on;
vanilla's other Flee point, farther away, is the real retreat and is sent. Sent, it read as arrived at once, released the site
and vanilla's Attack came back 0.5 s later (Attack / Flee / Idle every ~1.5 s, Atreides #2178, 20261218-012646).
Once arrival is observed, clear `fmt` so leaving the point cannot revive the retreat. Keep
the last accepted send time (`fmsent`) for duplicate Move suppression.
Let order phases and `micro.py` handle local targeting; the group focus below chooses
WHICH enemy a group on one mission fights, `aimod_leave` whether to leave the route or siege for it at all. Check time on target
and losses, especially when strike and micro disagree.

**Group focus** (`rules/focus.py`, COMBAT-PUSH item 3). Every `FGRP_T` s a pass gives each local group on one mission one primary
enemy across zone boundaries: the base-kill campaign's armies (claimed within `FGRP_CAMP_T`) around its base, and each Military
order on a structure in Engage / Action around its target (armies within `FGRP_MEM_R`). Another fight stays independent: an army in
no group keeps micro's per-zone focus (`ffoc`). Candidates: visible, attackable, at war (or a raider aimed at us), armed, within
LOCAL of the structure, passed by `aimod_leave` for the member and by the engine's `Entity.canFightWith` (reach, visibility,
attackable). The estimate is the engine's own `HPowerScore.offensivePotential` against the enemy's health-weighted armor
(`$HCombatStats.unitCombatStats`: health, armor, power, attack speed, damage modifier) plus each member's walk to its range
(`get_attackRange`, `getSpeed`). The detachment takes the best army-killers first (damage against the enemy over damage against the
structure's armor: siege specialists last), a member only if it shortens the kill by `FGRP_GAIN`, until the kill takes
`FGRP_QUICK_T`: units that cannot connect in time and excess damage stay on the structure. The enemy is killed first only if the
damage it deals before the structure falls (siege goes on) exceeds the damage it deals during its kill plus the structure's guns for
the siege delay: a nearly dead base is finished, a blocker that would hurt the group first is killed. Ranked by benefit per kill
second; the standing focus is kept unless a challenger is `FGRP_STICK_K` x better, it left the list (dead, hidden, unattackable, out
of reach, or refused by `aimod_leave`: a retreat past the wave guard ends the chase) or lost no health for `FGRP_STALL_T` s (observed
loss replaces the estimate when they differ by `FGRP_OBS_K`; the structure's fall time likewise, from a window the group sieged
alone). An enemy that comes back and hurts again is simply a candidate again. The pass sends the detachment ArmyFight itself; the rest
of the group is stamped to hold its siege (micro refuses its ArmyFight at an army), raze.py counts an assigned army as fighting
(never ArmySiege over it: killplan g1580) and strike.py prefers the group's focus as its target. An army released from an assignment
is sent ArmySiege on its structure at once. Occupiers of a neutralised village (within `CAPL_R`) and armies held by a flee, an
emergency owner, a worm flee or the capture leash are never taken. Rows `fgrp` (f, act set / keep / end, why, tgt, M, n, na, ttk,
dc, dk, T), `fhit` (the first observed health loss of the focus: tf, dl) and `fhold` (micro refused a held army's fight). Numbers
are provisional; judge by the rows. Preserve the
player's choice to let temporary armies leave lost fights. For a stalled heal, compare progress
within the same order and destination. Check the danger of the replacement route and avoid
sending the army straight back. See `heal/`, `rsguard.py`, `strand.py` and `rotate.py`.

**Worms.** `worm.py` handles exposed members, scores escape points and protects
accepted escapes. Preserve Resupply and the unaffected mission where possible. After release,
a recovery walk requires the original eligible order in Regroup. Do not replay an old attack
or overwrite Engage or Action. Evaluate simultaneous losses per warning, time away from the
objective, repeated escapes and completion. A single loss can cost less than abandoning a
capture. A siege in Action keeps its place while armies leave it one by one, but a remnant the worm flee leaves with
a live order balance under the retreat ratio (`WORM_CUT_B`) is cancelled with the order (`wcut`): the fled armies and the
remnant are free together and the next launch sizes the capture again, instead of 2-3 armies fighting the militia at b 0.03
(choamcouncil 011037, Atreides' Tuo-Al'mah Annex: 9 of 12 left in one pass at g1733 because the worm sat on the trailing
stack 270 from the village, the 3 that had arrived died or fled worn 110 s later). The retreat judge cannot do it:
its village balance only raises (`bkbal`) and the warzone counts no militia. The cut is only for a siege whose capture has not
started (progress 0) and never for a main base (a base strike wears the base down with progress 0 on purpose; `bkbal` judges it
two-sided). It is deliberately not a general rule "a siege in Action under RETREAT with no progress is cancelled": the live order
balance is no verdict on a siege (killplan / choamcouncil / govlead logs 2026-12-17..18: of ~40 Action sieges at b < 0.65 for 30 s
or more, 14 ended `Success` at b 0.003-0.1 with 0 deaths, one 3-army Annex 97 s at b 0.004-0.018; a Liberate of Tab-lab won in
333 s with the order at 1 army and b 0.001-0.05 once its capture progressed; of 40 `drain` holds 29 ended `Success`, also at
fc 9-11%); the fight retreat or `drain` ended every other losing siege within 20-100 s, 26662 was the only one that bled
110 s. A general cut needs a wear signal that the successes lack (deaths: Success 0, but Sand-fir 43397 lost one army at
b 0.08-0.4 and won) and is not built. **Worm rides.** `ride.py` supplies transport to a legal order. Keep the walking fallback and avoid
spending a thumper on neutral pillage. The engine refuses a ride plan unless a flood from the target reaches sand of our own
zones inside the worm range (REVERSING "Worm ride thumper slots"): the plan gate and the supply filters ask the engine's
own flood (`common._ride_reach`) and credit no ride for a target it refuses, so those orders are judged on their walk.

**Economy and doctrine.** Keep the requested policy of filling affordable command points and
favoring temporary units for overflow disband. Maintain scouting coverage (`orni.py`). Check
refinery access, wind, front defenses, airfields and slot reserves in `build.py` and `econ.py`.
Distinguish temporary effects from a persistent deficit. Check Oppression's aftermath and
Underworld HQ constraints in `oppress.py` and `uhq.py`. The `econ` row in `efc.py` reports stock,
net rate and days of cover. It omits future purchases. A spending plan must account for dated
obligations, recruitment, operations and Annex reserves once each. Verify the stock actually
available at the deadline. [Doctrine](strategy/DOCTRINE.md) and [gear](strategy/ARMORY-OPS.md)
contain build inputs. Editing parsed tables changes gameplay.

**Base siege spending** (user: "when my base is attacked by both factions i must at least wear them down and re-recruit units to keep fighting"; killplan 211827). While a faction's own main base is besieged, Solari, Plascrete and Knowledge go to what restores fighting power first.
The predicate is `bkstate.own_base_siege`: the main base is in a fight (`Entity.isFighting`) and below full life (a base heals only inside the Landsraad window, so any loss is damage taken), or a base-kill campaign is live on it (`bcseen` within `BK_LIVE_T`, any phase). It reads engine state and the campaign's own post, never `bcor` / `bcol`: those are written by a campaign member's sweep, and a besieged leader is no member. The base's fight is the signal because the lost power comes back only at the base: units are recruited at the main base only (`AIUnits.buyUnit`: `mainBase.recruit`), a damaged army heals only at an allied village / fortified village / active main base that is not fighting (`updateHealingStructures`), so a siege closes the healing at home and leaves recruiting as the one way back, bounded by free CP (cap minus upkeep). Killplan 211827: Atreides held `cp` 40 / `cpf` 0 from g840 to the end (10-11 armies, 24k Solari idle at g900, mp 300 full): neither Solari nor Manpower bound its army, the CP cap did, and vanilla never raised it (the CP developments carry `aiWeights` for the Military AI type alone, so an Economy-type AI scores the Military T1 slot at the bottom; Atreides researched SurvivalTraining, its prerequisite, at g1595-1621 and never Post-Trauma Reintegration). What yields while the predicate holds: (1) our own CHOAM stake (`choam.py` `_stake_buy`, mode `stake` only: why `defend`; route / bid / block stay, they end the match); (2) vanilla's `checkCHOAMShares` (`siegespend.py` siege-choam skips the call, its `nextCHOAMBuyTime` stays, row `sphold`): in 211827 it, not our rule, took the Solari: 26k to 500 at g1036-1132 (`chtx` src `ai`, 6.3 / 6.7 / 7.7k per 20-lot) and 3.4 / 2.2 / 2.2 / 1.7k at g1472-2267 during the siege, against 4.7k for our own five-share buys at g900-955 (`chtx` src `mod`); (3) every non-Military building pair (`econ.py` `econ-score`, NaN why `defend`; the data's Military domain and the Plascrete factory stay, the Command Post gets + STAND_BONUS); (4) research: owner `defend` above. What it adds: the Command Post unlock (Knowledge only), then the Command Post built first (1000 Solari + 500 Plascrete, `factionLimit` 1, +10 CP, military Solari upkeep x0.7). Unchanged on purpose: recruiting (vanilla's `checkCommandPoint` already buys one unit per `aiUpdate` while free CP > 0, nothing in `implInlineRecruit` is blocked by a siege), units' gear and operation casts (military spends), the own-base fight hold (`_rt_homehold`: armies fight on, the ring wears down). Known cost: vanilla's CHOAM buy waits the whole siege (a share bought later costs the same quote); Corrino's second base is not read. Live check: a razed-base match with an Economy-type faction: rows `sphold` / `chbuy` why `defend` while the base's life drops, `esteer` why `defend`, `rsteer` pick NewHomeland / CalltoArms with `req` 8, `bdone` Main_Command, then `snap` `cp` 50-55 with `cpf` > 0 and `armies` above the old cap; `chtx` src `ai` absent for the siege span.

**Operations.** Follow `ops.py`, `opsbrain/` and `sdrop.py` through agent assignment, slots,
purchase, readiness, targeting, cast and effect. Check faction availability and named game data.
An operation that would help after arrival can waste a slot if held throughout a remote campaign.
Compare actual overlap with the objective and alternative uses before changing a trigger.
Slot requests: one arbiter (`opsbrain/slots.py` `_slot_arbiter`, run first in the casting pass) answers release of an expired
held Cell Search, the assassination response and the campaign Supply Drop (member at plan level 2). While an assassination is
detected and no Cell Search is started or held, nobody else takes a slot, and `ops_scores` ranks Cell Search above every want and
the drop. The victim is the newest held op outside Supply Drop / Cell Search / Cease Fire / base-kill ops (the response falls
back to any held op). A cancellation counts only when the re-read complete list lacks the mission (`opcell`; else `opcfail`). The response cancels only when Solari covers the engine's Cell Search quote (`getMissionCost` of its available-missions entry; a cancelled held op is not refunded, so cancelling for a search nobody can pay would lose the op for nothing): `opsurv` carries the quote `cq` (-1 = not offered) beside `sol`. Base-kill kit preparation (Landsraad 2 agents, Defense Breaches / Administrative Burden purchases) is done by one member (`opsbrain/designate.py`, `kit_preparer`): among the factions publicly at war with the leader, the first in state order with a fresh kit post (`bckb`: holds or has started Defense Breaches), else the one with the most Intel among those with a fresh Landsraad 2 post (`bcl2`, with its Intel `bcin` posted beside it; first in order on a tie; killplan 590cda3d: first in order made Harkonnen (260 Intel) the preparer while Fremen (462) spent its Intel as a non-preparer; posted each campaign pass by `bkcamp/phase.py` like the muster's power posts; campaign passes run at plan level >= 2 only, which is also the level a member needs to be the preparer, so a level-1 member never posts and never ranks), else the first in state order; with its own plan level >= 2. No member reads another's plan level, agents or held ops, only these posts. A member that holds Landsraad 0 (agent steering acts on an unassigned agent, which exists only after the vanilla reroll every 600 s; `agent-kick` forces that reroll for the preparer, REVERSING "Agent assignment": 151125 Harkonnen g858-1906) yields to one at Landsraad 2 (Fremen); the kit gate (`kit_gate`) waits `BC_KS_KIT_WAIT` only while some member holds / has started the kit or posts Landsraad 2 with at least `BC_KIT_INTEL` Intel (`bckc`; Defense Breaches costs 500), else `BC_KS_NOPREP`; a main base under `BC_DMG_LIFE` waits for no kit, and a kit timeout stays over for that muster (`bckto`) (log `kitwait` field `l2`). Known cost: when nobody is at Landsraad 2 and the first member has every agent placed, nobody prepares the kit and the go leaves after `BC_KS_NOPREP` without it. The preparer reserves the kit's Intel (`opsbrain/buying.py`, `opbuy` field `kr`): while Defense Breaches is on its offer list (Landsraad 2, neither started nor held) it drops from the candidates every other operation whose Intel cost would leave it under the engine's quote of Defense Breaches (Administrative Burden included), except Supply Drop (the campaign's), Cell Search and Assassination (killplan 590cda3d: 100 Intel operations were bought as fast as the ~0.37 Intel/s came in, 39 to 462 Intel in the 555 s wait). A preparer at Landsraad 2 whose operation slots are all held cannot buy it (engine `implInlineStartMission` returns `NoOperationSlot`; killplan 165117: Harkonnen at Landsraad 2 from g1820 held Gear Sabotage, Decoy Thumper, Supply Drop, Scavenger Team and Combat Drugs in its 5 slots, the offered Defense Breaches started at g2152, 60 s after a slot freed by itself, and the 600 s wait had run out at g2135): the slot arbiter's request 4 (`opcell why kitdrop`, `opsbrain/slots.py`) cancels the newest held op outside `KEEP_BK` for it (Defense Sabotage is protected now), only for the designated preparer with a fresh Landsraad 2 post whose Intel and Solari cover the engine's quote.
Vanilla owns the Cell Search purchase and launch (200 Solari per search, one village per launch, `opvan`). Survival rows:
`opsurv` per change of detected / searching / held (detected by, progress, slots, Solari). The Cell Search candidate list is filtered (`opsbrain/assassin.py`): villages the engine already marked `CellFound` for the searcher are left out unless all are, because vanilla scores by neighbouring villages only and re-searched a located village (20261217-103134); an Investigate order, not a search, clears one. Assassination offence, cells and progress stay vanilla's; `opatk` / `opatg` only observe. An actor holding any active roleplay ban (`aimod_rpban(fac, null)`) gets vanilla's Marauders Raid refused in the launch wrapper (`rpblk` src `op`), since vanilla picks its village without a War test; Cell Search, Infiltration Cells and the assassination steps stay vanilla's.
Harkonnen Toxic Vapors (`opsbrain/vapors.py`, bought last of its loadout): cast on a zone only when the expected life removed from visible
non-mechanical enemy armies (power x min(life, 0.9), a moving army 0.3 of it) is at least `VAP_MIN_L` and `VAP_FRIEND_K` x what
our, allied and neutral armies there lose; a besieged village of ours, or a Military order's target zone while its nearest army is still
90-150 s away; never on a zone already carrying the trait.
Do not reuse a mission cancelled earlier in the pass.
Cease Fire on our own razed main base (`opsbrain/ceasefire.py` 2b, Atreides): cast on the base's zone when its life ratio is under
`OPS_CFB_LIFE`, an enemy force of at least `RALLY_MIN_H` stands near it and either the battle forecast at the base is under
`OPS_CF_HOPE` (we do not hold it) or the base's observed life loss (sampled over `OPS_CFB_WIN`, map `cfbr`) empties it within
`OPS_CFB_FALL` (180 s): defenders can "win" the field and still lose the base (killplan 20261217-221611: 1.05M vs 0.8M while the base
went 30% -> 4% at 100 hp/s and the held Cease Fire stayed uncast). The base takes no damage for 90 s while the defenders walk in or are
re-recruited. Never at full life, never with no enemy near. Rows `opcfb` (every test's input, 20 s per faction while held and under the
life bar) and `opcast` op MCeaseFire why `base`. The village case (section 2) is unchanged except that it never spends the Cease Fire
while the main base is under `OPS_CFB_LIFE` and losing life (the only copy went to a village at g1766 / g1868 in that match).
Buying: an Atreides without a Cease Fire started or held keeps `CF_INTEL` (500, the data price) Intel: `opsbuy` drops every other Intel
operation that would leave less (`buying.py`, kept: Cease Fire, Assassination, Cell Search, base-kill ops, a plan member's Supply
Drop). Why: Landsraad 2 opened Cease Fire at 42 Intel because 100-Intel ops had eaten the start 1000 (income ~0.1 / s), it was bought
only at g3600 (`opbuy` listed it from g2886 with Intel 397-488), 520 s after the base started to fall. Toxic Vapors (500 Intel, rank
last by design) has no such reserve: not changed (unverified need). Toxic Vapors (Harkonnen) gets the
same bar for its base zone (`vapors.py` a2, why `base`): the besiegers there lose 1% life per s. No other operation stops attackers
in our zone (GENERAL "Cease Fire"). The attackers' side of a Cease Fire on their target is `cfire.py`.

**Rebels / raiders occupying our village (contest, hunt).** The contest's floor (`cfloor`) and force size (`goal`) read the battle
forecast's their side only when the besieger is a faction. A raider-only occupation (`pf` null: rebels, a raid) is sized on `h`
(armies within LOCAL, movers, raiders there, cover), the measure the abort pass keeps judging at the group's core. The forecast counts
every at-war army within REACT_R's walk as able to join; Fremen held in a fight at Alifin 250-400 from Rabnah set floors of 330-780k against
rebels worth 75-280k (`hunt nogo cfloor`, 8 rows 2026-12-17 match) and the village stayed occupied (-100% production) for 150 s of real time.
Also for raiders: (1) a hunt's `abort supply` no longer ends the whole order for one short member: the short members leave it
(`_take_army`, they resupply), the others stay and the `weak` check judges the force that remains; only when every live member is
short does the group turn back (a 9-army contest of 372k against 48k rebels aborted 3 s after `engage`, g3570). (2) A structure
occupied only by raiders (no besieging / occupying faction) is never a rally danger structure (rally.py): its forecast side was every
Fremen army within 600 (734k against 90k of rebels), it walked the armies standing beside the rebels 390 to Sha-dud and conceded the
village twice. A faction army that besieges it makes it one. (3) Vanilla's Resupply pull (`no-regen-heal`, heal/picks.py) leaves a
fighting army alone when our armies within FLEE_R beat RETREAT x the at-war armies / raiders there (as the stack rule did for
a second fighting army). (4) A prio-10 vanilla Defense (main-base defense, Alifin / Arrakeen under a Fremen base-kill) taking a
gathering contest's armies is kept: the claim order is main-base defense > contest (Task claims); rebels do not outrank the capital.

### 5b. Strategic director

`strat.py` evaluates defense, an existing press, recovery and spare force before selecting
new pressure or falling back to expansion or harassment. Posture is a summary. Verify which
launcher reads it. For the village under pressure, trace these distinct checks.

1. **Pick.** `_press_reach` and `_launch_ready` share distance and trip eligibility with raid.
   The director ranks soft targets and checks action mode on the chosen village. A blocked first
   choice can defer another feasible target. Verify that the proposed force leaves enough home.
   Against the base-kill leader the reach is `BK_PRESS_R`; while the campaign's bound base is in attrition (phase 0, `Pm` under
   the muster entry bar, so the base is out of reach) it is `BK_ATT_PRESS_R`, so the leader's villages stay the denial (`bkpress` `rr`);
   from muster on the campaign (a member of a live one, `strat._camp_holds`: level >= 2, a member ran it within `BK_LIVE_T`,
   phase 1-3) keeps every army its arrival gate admits (`bkcamp _arrive_gate`: life >= `BC_DEP_LIFE` and arrival at the ring with
   supply; the muster counts and claims only those, a refused one is left to vanilla's resupply). `_launch_ready` (pick, keep,
   raid's count and selection) therefore takes for a leader village only an army the gate refuses, and the keep drops a press
   that still holds an admitted army that has not started its occupation (`strat drop why camp`); an occupation under way
   finishes. Phase 0 and a faction outside the campaign (level 1) use every spare army. Whether the village is one the stack
   can answer is the forecast's job, not the phase's: H (`_fc_theirs`) counts only the owner's armies that reach the village in
   FC_REACT_T, and in killplan 125641 the leader's visible armies stood 93-98% within 300 of Arrakeen in every phase
   (attrition, muster, strike, regroup), so the villages beyond ~480 of it (Marnit, Run-riyah, Qal-ur) are the undefended
   ones in every phase. The supply budget still bounds each walk.
   Spare armies (killplan 20261217-182854, Atreides won by Hegemony g3337: phase 1-2 held every admitted army of the three
   members for ~1600 s with one strike committed (g2200, spent by g2260); `bkpress` `ar` 60-105, `ay` 0, 0 orders on an Atreides
   village; reach was not it: `raid` `refuse ready` stood 28-149 from the village with `nr` 3-14 armies in reach). The user's rule:
   take the leader's territory while the base kill is not striking, never at the base attack's cost. While no strike is committed
   (map `bcsk` empty; phase 1 muster and 3 regroup only, level 2: the go itself is never capped, strike mass counts) `bkcamp/phase.py` posts a per-member quota (`spo` / `spq`): its share (reachable power
   `pmo` / `pm`) of `BC_SPARE_K` 1.5 x the go bar (`Da` x `BC_KILL`), 2.25 `Da` coalition-wide (wider than the kit release's 1.2:
   a go can commit within a minute). `muster.py` claims armies only up to it; the
   rest are left unclaimed and stamped (map `bcsa`, army -> time; `bcamp` act `spare`: `rq` quota, `rh` held, `nf` freed) and
   `_launch_ready` (pick, keep forecast, raid) treats an army with a stamp
   under `SPARE_FRESH` 20 s (or a kit wait release stamp, `bcrl`) as free of the campaign's hold, but not once the go is on
   (phase 2). The go starting or a strike ends the quota the next pass (stamps lapse, everything is claimed again) and the keep's
   `camp` drop fires only once the go is on or a strike is committed, so a walking press is never recalled by the quota's own moves; an occupation under way still finishes. A member
   below its share, or with no reachable power, holds everything. `M` still counts spare armies (as with the kit release); the
   held mass is what the go bars read. `bkpress` `ah` = armies in reach the campaign holds (admitted, not spare).
   Hegemony (engine: GENERAL.md, REVERSING "How Hegemony is gained"): the `ControlledRegions` level (600 / 1000, +1000 special) is
   set from the owner's current villages, so an Annex or Liberate of an Atreides village drops it at once; the Crafts Workshop
   (`CraftsWorkshop`, 8 / day, `THegemony_BaseGain_Flat`, special regions only) accumulates for the owner of its village, so a
   captured or liberated workshop village stops feeding the old owner. A Pillage keeps the village owned and does NOT stop the workshop (engine, decompiled 2026-12-17: REVERSING "Crafts Workshop
reading"; the village is Devastated, which also makes it untargetable for 20 days, so a pillaged leader village cannot be Annexed /
Liberated meanwhile: raid keeps its order, leader villages are DMZ villages and never pillaged). Village weight (`rules/vheg.py`
`aimod_vheg`: `HEG_SPEC_W` per special region + `HEG_CRAFT_W` per working Crafts Workshop; built, unrun): the leader-village press
pick counts the village's distance / (1 + `HEG_PREF` x weight) (after the joint rank, before the DMZ factor; only the leader's
villages; every gate and the spare quota unchanged), the village-reach steer scores a stepping stone x (1 + `HEG_STEER` x the weight
of the leader village it steps toward). Rows: `bkpress` / `strat` / `raid` start `hw` (the picked / target village's weight), `bklv` `hw`
(the largest weight boosted).
   Joint press: members of one plan (same `vtgt`, at peace with each other) judge a leader village together. Each posts its own
   power in reach of every leader village (`rules/joint.py`, maps `jpv` / `jpt`, refreshed each strat pass) and the pick, the
   keep, raid's launch and the siege gate (`sfc`) add `JOINT_W` x the fresh posts of the others (in the pick those pressing
   nothing or this village, later only those pressing it); a village an ally presses, or (the pick) where an ally pressing nothing has power posted in reach, is in the shared set (`jcn` > 0: only the public posts, so members picking in one window need no press yet) and ranks before every other village, ordered by the posted coalition total (own + the others', unweighted; `JOINT_PREF` / (1 + total), the list order breaks a tie), so the members converge; the nearest own army / softness rank only outside that set. Each member
   still sends only its own armies; `strat` / `bkpress` `jp` log the credit.
   Arrival (killplan 120610, `tools/leaderpress.py <log>`): the coalition's own powers summed 1.4-2.1M against the leader's
   0.64-1.05M (each member 0.3-0.8M, so each alone refuses `weak`: ready power 0.26 of the bar at the median), yet nothing
   met at one village: Harkonnen / Smugglers have no ready army for most leader villages (vanilla's siege check admits a
   village at most `SD_VAN_K` / (`SUP_U` x `VSUP_PATH`) = 1.33 x army supply from our land (a log estimate: the filters price the engine's own path since 2026-12-17, `VSUP_PATH` is only their fallback), supply 130-260, villages 314-506
   out: `bkpress` reach 6.5 / 6.1 of 9 villages), the stack (`Patrol` at Ulval, 3636 army-g) answers a village within ~65 s,
   and Birnin was launched solo by four members at four times (g1220, g2020, g3320, g3590), every one dropped or aborted
   `weak`. So a press launched on the partners' posts is judged on the same posts (`aimod_joint` pressing in the abort pass,
   as in the launch's final gate), and the members' arrivals are timed: a press records the village and the time its armies are
   due (`jlv` / `jla`, `joint_launch` after the order is made); a partner whose own armies would be due earlier than
   a launched partner's minus `JOINT_SLACK` waits (`aimod_jsync`, raid `refuse` why `sync`, `dly` s) and leaves when its
   arrival matches, so the farthest member leaves first. The wait ends at the partner's due time (no cap); an abort of the
   partner's press clears the record. Supply stays the other bound (Supply Drop, rides: sdrop.py / ride.py).
   Village reach (killplan 20261217-161849, Atreides leader g850-4239): Harkonnen and Smugglers placed no order on a leader
   village in 3400 s. `bkpress` (131 rows): Smugglers 0 soft villages in 46 rows (4 with no army in reach at all), Harkonnen
   soft in 11 of 49, Fremen in 22 of 38 (its S went negative in a third of its `strat` rows: the leader's stack within HOME_R of
   its land). Nearest leader village from their land (`raid` `sd`): Harkonnen 267-403, Smugglers 449-579, Fremen 142-377;
   `raid` refusals on them were `ready` (`n` 0 of `nr` 2-13 armies within the reach: the supply budget, `aimod_raidsup`) or `weak`
   (H 0.5-1.4M against M 30-740k). The campaign did not hold the armies: phase 0 until g2255 (Smugglers) / g2330 (Harkonnen), where
   `_camp_holds` is off and `S` was 270-800k; and `Pm` was 10-89k of a 1.2M `D` through every later phase, so the base was never
   struck either. The geometry is the cause: no spare army can be sent where vanilla's siege check refuses the walk, so
   the leader's side is judged only on the few villages with an army in reach.
   Why the first steer (e9b052b: neutral Annex candidates 90-200 from a leader village x 2 while our land is farther than 200)
   scored nothing (killplan 20261217-165117, Atreides leader g1280-4295: `bklv` n 0 in 83 of 89 rows, r 365 / 396 until g1900 /
   g2120, 232-270 / 366-416 after; `bkpress` `ar` 12-116 with `ay` 0 all match): (1) the candidate pool is vanilla's Annex list,
   villages within 1 + `ANNEX_ZONES` (+ `FAR_ZONES` Smugglers) zones of our land (`isInSupplyRange`), so a stepping stone
   farther out is never listed; (2) the 200 was a guess: the walk vanilla's supply check admits is SD_VAN_K x supply /
   (`SUP_U` x `VSUP_PATH`) = 1.33 x supply, and max supply in that match was Harkonnen 95-265 (median 175, walk 233, best 353),
   Smugglers 160-310 (235, 313, 413), Fremen 140-295: against leader villages 232-416 from their land only the best armies at
   full supply reach the nearest ones, and an army farther than 150 from the village is priced from our land (the whole `sd`).
   The geometry is real, so nothing fakes reach. Now `LV_R` is gone: the walk W is read from the armies (mean max supply x 1.33)
   and the steer scores the neutral candidates `LV_MIN`..W from a leader village x `LV_W` while our land is farther than W
   (a village annexed there leaves the leader's villages within the mean army's walk; no army, claim or Supply Drop moves, so
   the base campaign's muster and go are untouched; public data only: our armies and land, the leader's village positions).
   Next ring (killplan 173548: Harkonnen's only westward stone, Sand-fir, stood 447 from Tab-lab with W 260-330, `bklv` n 0
   g1880-3450): a neutral candidate in (W, `LV_RING` x W] from a leader village and nearer to it than our land is scores x
   `LV_W2` (1.5, below the in-W stone's 2.0); the denial drop keeps it the same way (Authority surplus rule unchanged).
   `bklv` `nc` / `dm` say whether vanilla listed any stepping stone; `bkpress` `as` / `am` split the supply refusals into
   out of reach even at full supply and a refill away (the Supply Drop cast for the campaign, `sdrop see why basekill`, is the other
   lever and stays the campaign's). It does not cut a press's softness bar (BK_PRESS 1.2 stays: no new evidence to retune it).
   Why e1cfb05 still placed no order (killplan 20261217-173548, Atreides leader): the steer scored (`bklv` n 1-3 in 19 of 27
   Smugglers rows, 8 of 32 Harkonnen) but the denial reading's drop (`bkden`, same function, runs after the steer) removed the
   same neutral candidates: they cost 123-258 against `DEN_CHEAP` 0.35 x `need` 104-246 (a capture that cannot start while
   every leader village is out of the walk), `bkden` n 3-5 in the same minutes. Vanilla's launch then ended `Invalid` (34 x
   from g1429; no candidate left) or, when one survived, `MissingResources` Authority (25 x) / `NotEnoughArmies` (14 x); the
   only orders on neutral villages from g1420 were Pillages. The reading keeps Authority for the base campaign's FOOTHOLD
   capture (muster.py; `footx` `den` 1, `cm` 104-246 against `au` 58-225), so a stone must not eat it: Smugglers' foothold
   came at g3140 (`footann`), the reading up g1420-2300. Now the denial drop keeps a steer stone (`LV_MIN`..w from a leader
   village) only when Authority minus its cost still covers the reading's `need`; otherwise it is dropped as before. No
   army, claim or campaign state is touched. Attribution is partial: `Invalid` coincides with `bkden` n 2-5 (Smugglers
   g1429-1973, Harkonnen g2161-3157) but Smugglers also had 83 `untgt` Annex drops; no `sxblock` / `lreach` rows.
   Why no stone was annexed in killplan 190306 (Atreides leader, Smugglers / Harkonnen g1010-3365): the map had stones for Smugglers
   (`bklv` n >= 1 in 32 of 34 rows, `nc` 2-4, `dm` 232-588; Damwahad 149 Authority was its focus g1270-2060) but not for Harkonnen
   (n 0 in 20 of 36 rows, `dm` 568: no vanilla candidate within 2 x W of a leader village until g2530). Authority was the block
   (`gfx` st wait Authority qty 37-105 on Damwahad, Authority 47-173 against 149): income ~0.27 / s, and the Underworld HQ installs
   (9 HQs g860-2763 at 44-86 each) passed the Annex reserve on their pay (`uhqp` pay 12 thr 12 at g1272, pay 48 at g1857: Authority
   150 / 159 against the 149 stone, then 64 / 115) or on a stale `acmin` (g1428, last scan 138 s ago; scans paused 290 s at g980-1270).
   Half the stone rows also fell under the denial drop (`bkden` within 65 s of 16 of 32; 4906091: a stone passes only with Authority
   >= cost + `need` 179-247, never reached: Smugglers peaked 285, Harkonnen 317). Built (unrun): the HQ cap keeps the Annex reserve
   fresh for `UHQ_LV_T` 300 s and lets no income HQ pass it while a stone was scored (`lvst`). The denial drop is unchanged (no new
   evidence against 4906091: the foothold came g3140 with the reading up g1010-2300; the choice is the user's).
   What `Invalid` is (decompiled 17 December): `tryAction` ends `Invalid` only when `getSiegeableVillages` lists nothing
   (its own check, before our wrapper) or `pickWeight` over the scored map returns no structure, both before any order,
   Authority reserve or army is touched, so a launch can never be invalidated after our drop: the drops only empty the
   map. In 173548 Smugglers / Harkonnen had 235 Annexation `Invalid` over the match, 110 / 91 of them before g1400 with
   no `bkden`; only g1429-1973 / g2161-3157 coincide with `bkden` (all 32 within 60 s of a `bkden` / `bklv` row), and
   there `Invalid` instead of `MissingResources` is the reading's intent (no Authority reserved for a stone). Per-pass
   proof is the `annempty` row (`f`, `k`, `n` vanilla's list, `has` entries still scored, `bp` / `dn` / `ut` / `sx` / `lr` /
   `re` / `st` = bkpart / bkden / untgt / sxblock / lreach / retry / stuck drops in that pass; the supply / press /
   tension / akeep / DMZ drops are `n - has - sum`): written when no positive score is left, per faction per 5 s.
2. **Launch.** Annex and raid use different paths. The director's pillage mode can produce a
   Liberate. Inspect the actual action. Vanilla's enemy-village gate in `siege.py` uses an
   ETA-based forecast over walk and siege before final selection. The `sfc` log is throttled.
   `siege-join` sizes the order over the same window (`siege_window`: walk + action per kind, map
   `sfw`) for an owned village, so the joined force meets the side the gate judged; other targets keep
   `JOIN_FC_T`. A force that cannot reach `JOIN_TO` x their side still launches as picked (no new gate).
   Vanilla's own pick counts only the target's structure stats + the owner's armies (REVERSING ~85), so a neutral
   village next to an enemy village reads as its militia alone (Gdak g1589: sel 4 vs 29.6k); the join's forecast
   side (`join` H 362k incl. Ey-ron's relief `fta` 231k) is what sizes the launch, and it took all 8 spare armies
   (M 331k < H 362k, still launched; won at fight b 149, Ey-ron's relief never arrived whole: `sengage` H 150k).
   Checked 011037: no launch blind spot there; a short force is deliberately not refused (strikes on bases / leaders
   must not be blocked). The Atreides 2-army Tuo Annex of g1800 was a 12-army order (g1697, M 649k vs H 367k)
   cut to 3 by `worm.build_worm_flee` removals at g1733 (9 in one pass, then 2 died), not a sizing miss; see Worms.
   Raid checks its selected group. Neither a press nor a passing gate proves an order was created.
3. **Keep.** `_press_force` includes Military orders on the target plus eligible spares. It uses the full-array forecast.
   Check overlap, late arrivals and the smaller window during occupation. A new enemy, loss of a
   route or reassignment can justify a drop. Inspect `strat` drop reason, `rw`, `reach`, `hold`,
   `hn` and remaining time. Raid's last verdict cannot explain an Annex failure by itself.
4. **Outcome.** Separate no launch, early cancellation, lost fight, completed objective and
   subsequent loss. Track enemy villages separately from neutrals. Improving completion by
   suppressing every difficult launch can still lose territory and the game.

### 5c. Contact tension

`tension.py` increases the value of close border pairs and influences contest and pressure.
Check whether the position protects a useful route or structure. Avoid rewarding the same benefit
again in the threat, value and faction modifiers.

### 5d. DMZ

`dmz.py` distinguishes border villages, enclaves and targets inside our side. Preserve the
preference for a neutral buffer outside and Annex inside, the distant unaffordable exception,
coalition protection and checks on truce breaks (`dmz` observes and proposes; the declaration is the pair
decision's, `pairs.py`). Consult the current action and border tests
before generalizing an incident to all factions.

### Objective selection

`value.py` estimates economic value. `board.py` posts tasks and logs hypothetical decisions.
`BOARD_LIVE = ()`. The portfolio compares a score-ordered sum of army values against one budget.
`tpick` and `tyield` do not allocate armies or cancel launches. The score interpolates between
combat thresholds. Check its predictions separately for neutral and defended targets before
interpreting the result as a probability. Count pre-contact failures separately from lost fights.

Keep arbitration observational until a competing task would actually benefit from the same
scarce units or resources by its deadline. Compare the cost of interruption with the gain,
include travel and occupation, and check whether both tasks succeeded independently. A higher
score alone is insufficient evidence to block a launch.

### Victory planner

Three chain functions share maps, every 10 s per faction, in this order. `bkill.py` `build_bkill_tick`
**observes**: for each enabled route (`Game.isVictoryAvailable`; none enabled, as in the testbed, reads as all
on) it keeps every faction's real days to finish (Hegemony from `hegfinish.py` `emit_heg_finish`: the cached
net production only, so a past tax jump is not in the rate, plus the next payable spice taxes (report date
`SpiceReport.getNextReportDate`, every 25 days, payable when the Spice stock covers `Contracts.getOutValue`, 1000 each; the next three
as steps, every report after them as a rate of 1000 / 25 per day, so a finish farther than 75 days is still found)
and up to three neutral captures (nearest to the main base; landing = max(nearest army's `aimod_eta`, Authority wait for
the cumulative Annex cost) + 1.5 days). A capture's landing is a lower bound (no defender or retake is modelled): for a capture the faction is EXECUTING (live order or running occupation), per faction and village (map `vhdue`) the earliest
landing ever forecast is kept, and once that time has passed with the village still not ours the landing is no nearer than the time
it is overdue; a guess (nobody is taking it yet) has no such clock, it receded 1 day per day and the finish counted taxes only (killplan 20261218-000633, Atreides c1 21 -> 29 d with no live slot, fin 105 d vs 53 real; overturns the guess part of 155b9e6). The clock also runs only on a capture executed without a break (`vhseen`: not seen executing for `VH_SEEN_GAP` 90 s = its order was cancelled and the village is still not ours -> new clock): killplan 20261218-003120 on 61c38ed (before e410e70) read Atreides' Annex on Sha-dud 77 d at its order (it landed 4 days later) because the guess-era clock had stored a landing forecast of g~210 for that never-taken neutral village, so the new order read 2300 s overdue; e410e70 stops guesses from setting it, the seen stamp stops a cancelled order's from. An executing capture's day is its order's walk + the rest of its siege (neutral 1.5 d, enemy 6 d), the Authority wait of its own cost only while nothing is paid, then the clock. Past the listed slots the captures go on (like the taxes past the listed three) at the SLOWER of one village per `VH_ORDER_GAP` 10.7 days and what the faction's Authority income buys at the dearest slot's engine Annex cost (`getOccupationActionCost` with the faction's modifiers; every faction's villages are Annexed, only the Fremen also Liberate), at most the villages left that are not its own (`vhfr`, cost `vhcs`; a stock is spent by the slots' own waits); the public guesses are spaced by one gap (one order per gap). The clock's origin (killplan c98fb6e3: Atreides' 1800 special read 'lands in 7 d' for 60 days, g3140-4800, `vheg` fin 7 vs 31 real; the
coalition retook what it took). The clock ends when the village is ours. A capture landing after the finish counts for nothing, so a plan that needed it
is dropped; observation only, no request is posted and nothing reserves Authority here. Row `vheg` (tx payable, td days
to the tax, tn taxes and cn captures counted, cm captures dropped, c1-c3 landing days, fin / fin0 days with / without
captures, sv saved; the key `p` is the passive production per day x 100). There is NO observed-rate window: a faction's hegemony gains in jumps (villages, taxes), so a rate read off its past
measures the last jump (killplan 0a798807: 216 / day at a flat 21.4k, el 32 -> 103 when the jump left the window); a faction with no payable tax
and no passive production has no hegemony finish (route none) and is the leader by position only (`LEAD_HEG`).). CHOAM and Governor read from
`rules/choam.py` `chfin` and `rules/council.py` `cnfin`, no own projection; an absent estimate is no route), the nearest enabled one (`bkd`, a deadline) and a padded ETA for ratios (`bke`, one day
more, kept only for ratios). It detects the coalition leader (clear holder, ratio and confirmation
gates). The `ETA_Q` bound on the best ETA does not apply to the hegemony top at >= `LATE_HEG`: its position makes it a threat, its days
(150+ at 10k to go) do not, so the `LEAD_RATIO` test against the next finish alone names it (killplan 134810 / 125641: Atreides 20.1k / 20.6k from g~800,
eta 161 vs 259 = 0.62, the lead 3.2k under `LEAD_HEG`, named g2110 / g1870 when the days fell to `ETA_Q`). A faction at >= `LATE_HEG` hegemony and `LEAD_HEG` 3500 ahead of the second is the leader whatever the ETAs say (GENERAL "Leader containment", ~3-4k; the sitting holder keeps it down to `LEAD_KEEP` 0.5 x that, and stays late down to `LATE_KEEP` 0.9 x `LATE_HEG`: killplan 20261217-151125, Atreides 20.6k -> 18.8-19.6k at g1080 under the coalition's own village cuts, 2.2k ahead, was dropped at g1170 and every plan fell to level 0 until g1600); a sitting leader that is >= `LATE_HEG` x `LATE_KEEP` and within that band of the top faction stays leader whatever any ETA says, and its route reads `heg` unless another route's real finish is within `ETA_Q` (hegemony is a position; the rate estimate of a faction that gains in jumps is not: killplan `0a798807`, Fremen 2k behind read 39 days vs Atreides' 101 at g1740, the leader was dropped and its pact got peace from the whole coalition until g2130). A faction with a payable tax always has a hegemony finish (taxes continue as a rate past the listed three; the observed-rate window `bkr` was removed in caf21e9, Settled decisions). An imminent real finish (`IMMINENT_D` days, strictly the nearest) is examined there: it
Overtaken leader (`bkill.py`, label `ot_k`): the position band above holds a sitting leader that is within `LEAD_HEG` x `LEAD_KEEP` of the top, which also kept a leader that another faction had already passed. Now, when the late hegemony top (>= `LATE_HEG`) is another faction with more hegemony and a real finish (`bkd`) no later than the sitting leader's, it becomes the candidate and the usual `LEAD_CONFIRM` hold applies (no 3500 lead needed; a tie in days goes to the one ahead in hegemony, so the tied 17/17, 13/13, 9/9 days of killplan `20261217-173548` no longer keep the old leader). Every reader follows the leader: the plan target, war, truces and the trade gate (`tradegoods` / `trade` block deals with the plan's target, `blocked leader`), so members stop feeding the front-runner without a separate rule. A kill about to land still outranks the switch (`VP_CLOSE`). Cause of that match: Fremen passed Atreides at g4680 (28818 vs 28598), the band kept Atreides to g5120 and Fremen won at g5250. Live check: `bkill act leader tgt` within ~90 s of a `vheg` overtake with finishes not later; no `dsend` to the new top afterwards; no leader flip-flop rows.

Overtake margin and contenders (killplan `20261217-231522`, Atreides 22.4k after the coalition's own Annex of Birnin g2795, Fremen 23.7k with a real finish 73 vs 97 d inflated by that denial: `ot_k` crowned Fremen g3070 after the 90 s hold = 3 game days, Smugglers and Harkonnen truced Atreides at once, the war on Fremen was blocked by their own truce until g3240, Atreides led again g3510 after a tax). The overtaker now also needs a lead of `OVERTAKE_K` 0.175 x its own distance to 30k (1750 at `LATE_HEG`, ~1100 at 23.7k, ~260 at 28.5k, so the 173548 last-stretch case still swaps): a tax / Annex jump is 1-2k, a few hundred far from the win line is a race, and every swap drops the campaign, truces the old leader and wars the members. Overturns the "no 3500 lead needed" of c0aa06b only below that margin. A hegemony contender of the leader (`bkstate.heg_contender`: >= `LATE_KEEP` x `LATE_HEG` and within `LEAD_HEG` x `LEAD_KEEP` of it, either side) is no coalition partner: `aimod_pstance` reads it as stance 0 and `aimod_bkprop` sends it no truce, so a denial never hands the other half of the race free time (public numbers only). The `LEAD_CONFIRM` cap of b303022 only shortens the hold of a candidate within ~8 days of the finish; it did not cause the flip.

Live captures in the Hegemony forecast (`hegfinish.py` `_live_annex`, `_scan_captures`; killplan `20261217-223720` choamcouncil: every AI's finish was 18 days
wrong because the capture slots were filled from the 3 villages nearest the main base with an Authority-wait model while the real Annex was under way).
Peaceful Annexation in the slots (`hegfinish.py` `_live_annex`, `_peace_ok`; killplan `20261218-005819`: Atreides won g3839 on Kul-Al'nin, Qadram, Aldalus, Damwahad,
Aranin with 5 ArmySiege in the whole match, no Annex order after g521, no `pannex` row = vanilla's own `checkPeacefulAnnexation`; 528 `raid skip rcamp` rows covered all five because
none was a forecast slot). Engine (`CaptureComponent`, REVERSING "Peaceful annexation"): the village keeps owner null while `Structure.capture.captures` holds an entry
`{kind PeacefullyAnnex, faction, startTime, duration}` (5 days = 150 s, x `Capture_Duration_MRatio`); it is replicated state of every village (the code has no vision gate, the HUD shows it to the capturer
and allies only), so both pictures read it. A running capture is a LIVE slot (days = (startTime + duration - now) / DAY; its cost was paid at the start: no Authority wait, not added to the
cumulative cost). The likely next one: for an Atreides, a neutral village that is not Devastated / HostileVillage and passes `_pannex_ok` competes with the army route as
(Authority wait of the own picture, none in the public one) + `PA_DAYS` 5, no walk; the sooner wins (mask `vhpk` / `vhpk` + `p`, logged `pk` / `pq`). What stops it: the village turning Devastated (a
Pillage: Untargetable + `TAbility_Block` abort the capture with a full refund, `CaptureComponent.update`), an owner change by anyone's Annex (`clear`), Sanctuary; war does not. So the leader contest
(`capcontest.py` reading `vhu1`-`vhu3`) now sees these villages and a plan member may Pillage one (0.5 d on a neutral village) or Annex it first; the base push keeps its armies as before (`pressready._camp_holds`: a
neutral forecast capture counts as the campaign's cost, a Pillage / Annex takes only spare or refused armies), no new gate on a base attack. Row `vheg` carries the slot villages (`u1`-`u3` own, `pu1`-`pu3` public, `__uid`, -1 none) to check the choice.
**Vanilla's peaceful annex against our Annex (`pstart`, rules/pannex.py).** Vanilla's start (`checkPeacefulAnnexation` -> `useAbilityOn`) now logs `pstart` (f, tgt, au, inf, cost, ic, days). Weighed on choamcouncil 011037
(Atreides, g1847): the Marnit peaceful annex cost 200 Authority + 50 Influence, took 150 s with no army and finished (ours g1997, Hegemony +1.8k); the Tuo-Al'mah Annex it displaced had never paid (cost 168-192, no
occupation started, its armies held by a Tuo Liberate from g1940, pr 0) and the cheap Zay-dak (cost 18) was still affordable after (28 Authority) but was never launched (a launch-path gap, not an Authority one). So the
verdict is that vanilla's start stays: it is the sure capture, paid at the start, and `_pannex_ok` (villages, Influence plus the council reserve, hops from the base) already gates it. No cross-gate was added. The cost is
paid when the use runs, so no spend is pending afterwards: `focus`, `aswap`, `astall` and `capcontest.annex_afford` read the live Authority and already see it. What they cannot see is the start that is about to happen;
a forecast of it (the same predicate as the gate, plus vanilla's `neutralAdjacencyRatio` and distance limits) is left to a live match that shows the plan losing Authority to `pstart` more than once.
Two pictures per faction, scanned together every `VH_T` s:
- PUBLIC (maps `vhc1p`.., `vhw1p`.., `vhl1p`..; the only one the published finish `fin` reads, hence `bkdh` / `bkd`, the leader, coalition, vplan, raids): a
  capture slot is a village whose `SiegeComponent.getOccupierFaction` is the faction with `getOccupationActionKind` "Annex" running (a human's too), days = (1 -
  `getOccupationActionProgress`) x the siege days (1.5 neutral / 6 owned). Taxes and Hegemony are public as before. Every other slot is a guess: the villages that land soonest (not the three nearest the main base: killplan 20261217-223720, Fremen's
  slots read 40 / 19 / 38 days at g1540 because the three nearest were costly enemy villages, 160-233 Authority and a 6-day Occupy each, charged cumulatively against a stock of
  173 at +7 / day, `(cum - stock) / aprod` = 18-38 days, while the village it really took, the neutral Rab-mur 384 from its army, cost ~150, was affordable at once and landed 3.8 days
  after its order; the straight walk 384 / `CONTEST_SPD` 6 + the 1.5-day Annex = 3.6 days). The public guess = the nearest army's straight walk + the siege, with NO Authority term (a
  rival's Authority stock / flow, army power and village count are shown only with intel: `Data.information` AuthorityStock, CumulatedUnitsPower, NbVillages through
  `SpyManager.canSeeInformation`), plus a lag for the decision: `VH_GUESS_LAG_WIN` = 3 days when that capture alone closes the gap to 30k (Fremen ordered 73 s = 2.4 days after
  the grant), `VH_GUESS_LAG` = 6 days otherwise (half the measured 10.7-day gap between one faction's Annex orders late in the match; re-tuned from the flat 6 of b303022 with the
  Fremen evidence). The own picture keeps the Authority term from the faction's own stock. No order of
  any faction is read: a rival's `aiOrders` is its private plan.
- OWN (maps `vhc1`..; read only by the faction about itself: its row fields `fr` / `lv`, the slot verdicts `vhs`, `annex/focus.py`, annex scoring): the same plus the
  faction's OWN Military orders with `siegeAction` "Annex" in phases 2-5 (Preparation..Action) on a village not its own, days = the slowest order unit's `aimod_eta`
  walk (none in Action) + the rest of the siege; an unpaid order also waits for the Authority of its own cost. Unlagged, so a faction's plan still pursues a capture it
  could order.
Row `vheg` adds `fr` (own unlagged finish), `lv` (own live slots, mask 1 / 2 / 4) and `lq` (public live slots); `fin` / `sv` are the public ones.
Known limitation (open): the occupation is read without a vision check. A player sees a siege on a village only with vision of it (REVERSING "Is a siege on another
faction's village public"), and `fin` is one global value per faction; a per-reader finish is not built. Warning time: in choamcouncil Fremen's order was created
g1451, Action began g1491 and Success came g1564, so the occupation is readable at most ~2.4 days (73 s, militia fight included) before the capture; the old forecast gave
none. A faction that finishes by a capture is `imminent` (<= `IMMINENT_D`) from that moment and crowned on the next pass, with ~1.5-2.4 days left, not enough to mobilize
a raid: the public picture cannot warn earlier than the occupation, only the Hegemony / tax part of the forecast can.

Leader confirmation and truces (`bkill.py`): `LEAD_CONFIRM` (90 s: a changed candidate must hold it, so a finish estimate that jitters a few days does not
swap leaders; first set in the baseline) is now capped by the candidate's own runway: hold = min(`LEAD_CONFIRM`, (its real days - `IMMINENT_D`) x `DAY`), so a
candidate 7 days out holds 60 s, one at `IMMINENT_D` crowns on the next pass (the same as the imminent rule), one far out holds the full 90 s. Nothing
is overturned: the flapping guard stays for every finish farther than `IMMINENT_D` + 3 days. Coalition truces (`build_bkill_propose`) are never proposed
to a faction whose real finish (`bkd`) is within `IMMINENT_D` days or no later than the leader's: that faction is a contender (killplan 223720: Fremen, the
real finisher, was truced with Harkonnen and the Smugglers against Atreides' 5-day guess).
needs neither the clear-holder gate nor the ratio gate and confirms on the next pass. `victory.py`
`build_victory_tick` **decides** and is the only writer of the response, target, reason, needs and
level. One race edge: **accelerate** starts when our padded ETA is at most `SELF_RACE` 1.0 x `LVL_ENTER` 0.8 x the leader's (a clear lead: Fremen 135 vs 138 d, 81 vs 83 d took it and left the base window of both, killplan 20261218-000633) and is kept while it is no later than the leader's (`LVL_HYST` wider until the review): a later finish loses the race unless the leader is stopped, level 0. **Intervene** (the kill fits before the
leader's real finish) is level 2. **Disrupt** (a kill cannot finish, hegemony leader) is level 1: war
on the leader, its villages are the targets; it also answers a CHOAM leader whose finish is limited by Solari
(`chlim` money: shares do not move with a war, but devastated villages cut the income the finish is bought with). **Deny**
(governor leader, or a CHOAM leader limited by the pool / cooldown; kill cannot finish) is level 0, no war follows from
the label: the Governor counter is the council ballot (below), a CHOAM leader gets the CHOAMDilution vote, and the
row's `gap` is `-` while the council holds a deny objective (`cnobj`), `vote` when it does not, the CHOAM limit (`pool` /
`cd`) otherwise: a CHOAM leader's win is reachable only through the pool: shares held by other players never return to it. `chlim` `held` (the other holders' shares plus what the other BUYERS still take from the pool by `CH_NONE` days reach half of the total after generation; a buyer = a CHOAM-suited kind of ours or a holder at `CH_RIVAL_MIN` 10%; its take = its Solari + net rate x days at its own quote, divided by the price climb of the leader's own purchase, at most pool + generation + Minor Houses; maps `chcap` / `chtake`; a lone holder with money and no other buyer stays a threat, two or three big holders end it for everyone; rivals' future purchases are an assumption of the model, the block purchase below counts only shares held now) -- a kind without a CHOAM stake takes route / bid only while `chtake` is 0 for it (nobody else a buyer), so route choice and buying agree removes its CHOAM route altogether (no `bkdc`, no `rl choam`); while it is not held, an AI whose target is that leader buys the missing shares itself (`chbuy` mode `block`: whole block must fit in the free Solari and `CH_BLOCK_PX`), and a money-limited leader gets the war only when that block costs more than our Solari (`chblc`). The route / bid stake of `_stake_buy` is only for a kind with a CHOAM stake (Corrino, Harkonnen, Smugglers); Atreides / Fremen etc. never buy for the win (killplan 114800: Atreides and Fremen bought in mode `route`, four factions at 14-21%). **Council steering** (`rules/council.py`; REVERSING "Landsraad council"): the estimate pass derives one objective per AI of ours from victory.py's `vobj` / `vtgt` and the route map `bkrt` (map `cnobj`): `deny` = our response is deny on a leader whose route is `gov`; `dilute` = our response is deny on a leader whose route is `choam`, our own CHOAM share is under `CN_DIL_OWN` 25% and our route is not `choam` (the CHOAMDilution resolution takes 20% of every player's own shares; REVERSING "CHOAM market"): its ballot is every usable vote on CHOAMDilution yes when it is on the agenda (it is random, cooldown 2 councils, only while a faction holds over 30%), else vanilla's; `hold` = lead / accelerate on our own `gov` route while we sit on the charter; `pursue` = the same, eligible, not yet governor, and also with no leader at all (response `none`) while our own best route is the Governor: pursuing the charter is the faction's own opportunity, not a response. An eligible Governor candidate whose real finish (`cnfin` days) is within `ETA_Q` makes the bkill leader detection late (rules/bkill.py), so the others can name it leader and answer `deny`. A `VANILLA_FACTIONS` faction and a human have none. `pursue` invests (`investOnCharter`, one click per estimate pass, about 3 for score 50, early in the 20-day wait scores most) until the Governor charter is the next council's: the slot goes to the highest eligible score, so the target is max(50, the best other charter's score + 1) (`cnest` `cs`; it only grows at a council's end). When the Influence stock does not pay the clicks to that target the charter cannot make the agenda: no click, nothing reserved (not even the votes), objective row `pursue/wait`, re-read every pass. The ballot (wrapper of `Politics.placeVotes`, vanilla first): `deny` puts every usable vote on LossOfRights yes while another faction governs, else on the Governor charter's `no` choice or our candidacy, else (two or more candidates: the ballot has no `no`) on the first candidate that is not the leader we deny, only when that leader is on the ballot, sized to the margin and not to the stock: the deniers vote one after the other and the open ballot is readable (REVERSING "Landsraad council"), so each asks for (the votes on the leader's choice now, minor houses included, + what the leader may still cast while it has not committed + 1) less the votes already on our choice, rounded up to 10, at most every vote the engine still takes. The missing votes are paid once, by whoever votes next: no share of the margin is assumed paid by another faction (whether it denies is its own, private plan), and a faction that already voted counts only through the votes that landed on our choice; when the margin cannot be covered by our own ballot plus the votes already on our choice, the faction casts only its income votes (`getCachedResNetProd` of CouncilVote, rounded down to 10; `getFactionPlacedInfluence` charges only the votes cast beyond the income, so they cost no Influence; row `cnact` `fl` `free`) and keeps its stock: the next denier reads them on the open ballot and pays only what is still uncovered when it votes (pivot4 `20261217-223125` council 8: Smugglers voted first, could not cover 266 alone, was all-in and paid 190 of 190 Influence; Atreides then cast 0 with 100 income votes unused; the income votes of the three alone would have covered the margin at about 8 paid Influence). This replaces the all-in ask of df1c106 / 7fd46cf for an uncoverable margin (the Diplomatic Congresses ballot already kept its Influence there); the price is that a margin only reachable with every denier all-in is no longer bought, because no denier counts the others' unconfirmed votes; the ballot also covers what the uncommitted factions not publicly at war with the leader may still cast (`getFactionVotesLeft`) on the leader's choice, when its votes afford it, else only the leader's bound; the uncommitted ones at war with the leader are logged (`nd` / `pl`), never counted, and an apparent ally that already voted without a vote on our choice is recorded (pair map `cncd`, rows `ab` / `ak`, `df`: observed conduct, read only by our own ballot, `CN_DEF_TTL`) (rows `cnact` `cap` / `ld` / `sd` / `nd` / `va`; deniers on different candidates each size alone, votes on other choices are not counted); `hold` on LossOfRights no; `pursue` on our candidacy; the paid votes vanilla spread over the other resolutions are zeroed first. No objective: vanilla's ballot; the resolution not on the agenda: vanilla's ballot, trimmed to the reserve. **Influence discipline** (`rules/councilsteer.py`, rows `cnobj` / `cnact`): (1) `watch`: a faction with no council objective of its own while another faction is publicly eligible for the Governor charter (it has an entry in `cnfin`, the estimate pass's own public map; `cnest` `el`) keeps the usable votes of the strongest such rival less its own vote income, never above its stock, in `cnres` only (no `cnobj` entry, so its ballot logic is unchanged; the `cnobj` row says `obj watch`). Before this a faction paid its whole stock on unrelated charters until victory.py named a leader (pivot4 council 7: Fremen eligible from g4149, the deny `cnobj` only at g4269, the denial at council 8 won by 3 votes). The reserve is the same stock readers use (wars, Annex, trim), so a rival's eligibility also holds those back. (2) `lost`: in `cv_trim`, each paid vanilla ballot on an agenda resolution whose open ballot already decides against it is removed (`setVotes` 0, row `cnact` act `lost`, `n` the votes we held, `want` the best other choice): the votes on our choice (every holder, minor houses included) + everything the uncommitted factions may still cast there (`getFactionVotesLeft`) + the tie-breaker's 9 is below the best other choice. Only a later voter can know; the first voter's ballot cannot be judged. Raw votes are compared (the compile scales them by attributes 1104 / 1105 / 1142; unverified live). (2b) `cut` (a ballot that wins by more than the opposition can add, c. 2026-12-18, build 61c38ed choamcouncil: AgendaContracts 402:34 with ~300 Influence paid, PortfolioScrutiny 573:61 with ~320, Trial of the Great Houses 623:60 with Harkonnen's 430): right after `lost`, `emit_surplus_cut` (rules/councilsteer.py) cuts each paid vanilla ballot on a yes / no agenda resolution (not the faction votes: the Governor and Diplomatic Congresses, whose compile scales per candidate) to the smallest step that keeps `our side without our ballot + kept > reach`, never below the free votes (0 votes when the others already win it alone). `reach` = the best other choice's votes now (every holder) + what each uncommitted faction may still cast (`getFactionVotesLeft`, all of it against us; a later voter who joins us only adds) + the tie-breaker 9 + CN_CUT_MARGIN. Engine facts (REVERSING "Vote timing and the open ballot"): the ballot is replaced by `setVotes` until the faction commits, nothing is charged before `closeVotes`, so a cut needs no refund; a faction sees every earlier faction's ballot and only the minor houses before the first, so the early voters keep their ballot (their reach is the whole uncommitted field) and the late ones trim; the cuts add up safely because each is sized against the full reach of the factions still to vote. Row `cnact` act `cut` (`n` before, `want` after, `cap`, `ld` reach, `sd` side without us). Untouched: the `block` race, `emit_shed`, `lost`. Raw votes again (attributes 1104 / 1105 / 1142 unread; CN_CUT_MARGIN 10 is a guess). Open: a vanilla ballot on the winning side of the Governor / Congresses vote is not cut. (3) `block` (the cheaper deny): while our objective is `deny` and the Governor charter's score is at least 50 and not below the best other eligible charter's (`cs`, id found by the estimate pass), invest in that charter (`investOnCharter`: the engine's `chooseNextCharter` takes the highest score, a tie the earlier `firstInvestmentTime`, which every addition resets, so the target is the Governor charter's score + 1; each click costs 10 and adds `getInvestmentIncrement`, ceil of the days to the next opening) when the clicks to the target cost less than the deny reserve (the leader's usable votes less our income, capped at the stock) and the stock pays them all; one click per estimate pass, any denier's click ends it for all (`cs` > `sc`). Row `cnact` act `block` (`r` the charter clicked, `n` its score now, `want` the Governor charter's score, `tg` the clicks' cost). The charter that gets the slot instead goes on the agenda and may be won by a faction (a charter is the Governor's prerequisite): it is the one that would have been chosen without the Governor charter anyway. **Influence owner**: council.py is the one owner; map `cnres` holds what the objective needs by the next council (sized by the contest: the engine's usable votes `getFactionSpendableVotes` of the side to beat, less our vote income, plus the clicks the charter still needs, never above the stock; `deny` / `dilute` beat the leader they answer, `pursue` / `hold` the SUM over the factions publicly at war with us, and over every other faction while we are the State's public leader (`bkl`); another faction's objective `cnobj`, `bkv` or `vtgt` is its private plan and is never read, so the reserve is the open opposition, not a forecast of who denies) and `council.inf_reserve` is the reader. The ballot is a reader too: when the objective's resolution is not on the agenda, vanilla's ballot stands but whole ballots of vanilla's are dropped (agenda order; a ballot cannot be scaled, `setVotes` replaces it and the choice voted is not readable) until the Influence it pays leaves the reserve in the stock (`cnact` act `trim`: `n` the Influence still paid, `want` the reserve). Readers add `inf_reserve` to their own floor: **wars** (`aimod_pdec` and vanilla's order war, rules/pairs.py) wait while Influence - the engine's own quote for that war (`HDiplomacy.getWarDeclaringCosts`, read per target) is under the reserve, re-read every pass (`pdec` act wait why `reserve`, order: act blocked; no stale wake record), except the base-kill war (bk proposal): that war is the objective of the plan, so the council steering does not hold it back; dmz only proposes; the **peaceful-Annex gate** `_pannex_ok` needs `PANNEX_INF` + reserve (pannex gate and the siege launch gate). **Resolution actions** (`checkResolutionDecisions` placeCost <= 20 Influence each, `checkActionsOnActiveResolutions` cancel 100) stay vanilla's: the drain is bounded, a skip would be a guard, and a cancel of a resolution aimed at us protects a governor (REVERSING Landsraad council). Still to read it: sendTrade Influence bundles and treaties (dipobs / offercap, another change). **Lead** and **none** are level 0. **Diplomatic Congresses** (a faction vote: its winner gets `Faction_ForceTruce`, `ImproveRelations` with every player it is not at peace with, `HEffect.fireEffect`, verified on `fireEffect`; 11 passed Diplomatic Congresses resolutions in 8 matches ended base-kill and dmz wars, `105315` g3001 / g5402): every AI of ours with no other council objective judges what each candidate's win does to it, with or without a named leader (`_judge_congress`, rules/ballotviews.py). A win ends every war of the winner, nobody can refuse; per war of the winner the score is: a war of OURS is valued by `aimod_cgwar` (rules/cgwar.py: +1 worth keeping = the war of our plan on the leader (pair stance 1), a siege we hold (`psh`), or none of our structures besieged and our visible army power above theirs; -1 to be ended = one of our structures is besieged now, or their power is not below ours) and moves the score by -16 / +16; a war between two others costs 1 only when it is a coalition war on the leader our plan names (a partner's or the leader's win ends it); any other war is nothing to us. The faction backs the best-scoring candidate (the most open-ballot votes among equals, the first in the list on a tie, so voters who score alike pile on one) only against a worse-scoring rival that can still reach a vote (its open-ballot votes + what its faction may still cast while it has not committed; our own never counted) and sizes the ballot to cover that rival (`need` = rival + 1 - the votes already on our choice, rounded up to 10, never above the free votes plus the Influence above its reserves `inf_reserve`; a besieged main base ignores the pact reserve because peace by this vote beats one pact). The cheapest sufficient vote: free votes count first and the engine charges only what is beyond them. Nothing at stake (no worse candidate can reach a vote: `cnact` `ag` 3, `fl` none), or the margin not coverable / not affordable (`fl` keep): no vote, our own vanilla ballot on it is cleared, the Influence stays. It never pays to back a candidate whose win ends a war it wants to keep: our own candidacy scores like any other (a faction backs itself only when its own wars are ones to end), and a candidate at war with us scores by that war. `ag` 1 = the best candidate backed against a worse rival, 2 = the same while every candidate costs us a war (the least-bad one), `cgs` / `cgr` the scores of the backed candidate and of the rival. It abstains (`cnact` act `abstain`) only with no faction candidate. Overturns: e4ffaa8 (the member leading the open ballot backed, `_pick_sacrifice`, which could back the voter itself and end its own base kill) and 2e954bf (only a plan faction acted, and only against a named leader, so with no named leader nobody voted: pivot4 `223125` g3002, Harkonnen won 29 to 28 on the Minor Houses' votes and the three wars on it ended); the evidence is killplan `221611` g3002 (Fremen paid 190 Influence to win the vote itself: its own war on Atreides, the base kill it re-declared 36 s later, ended) and pivot4 `223125`. Ruled out: abstaining while the leader can win (151125), the per-voter 'first other' fallback (134810), pooling the members' remaining votes (114800: an assumption about their choice, read from their plan levels), and any reading of a rival's private plan: only public wars, the open ballot and our own state feed the score. Later voters see the votes already on a choice and the committed factions, so the last voter (the one that knows every rival is committed) decides most ballots; an earlier voter sizes against an uncommitted rival's whole remaining votes and so usually keeps its Influence. The per-council assessment row `cnasm` (once per faction and council, before its ballot) records what the leading outcome changes and the three stocks the owner weighs: Influence `inf`, the reserve `rv`, the votes already placed `pi`. An AI with a council objective (deny / dilute / hold / pursue) keeps vanilla's Diplomatic Congresses ballot, except that the paid part of it is zeroed to make room for the objective's ballot (the free votes stay). Live check: `cnact` obj `diplomatic_congresses` rows with `cgs` / `cgr` / `ag` / `fl`, `cnr` `wk`, `dstat` War -> Peace pairs after the vote.

**War chest** (`rules/bkill.py` `build_bkill_propose`, map `wrsv`, read by `council.inf_reserve` as `max(cnres, wrsv)`): while a faction is in the plan (level >= 1) and not at war with the leader it names, each pass publishes the engine's own quote of that war (`HDiplomacy.getWarDeclaringCosts`, ~52 Influence; empty quote: nothing) and removes it once the war is declared or the plan ends. Every Influence spender that reads the reserve keeps its stock above it, and `placeVotes` trims vanilla's ballot to it even for a faction with no council objective (`cnact` act `trim`, `obj` none). Killplan 71cad88c: Harkonnen's Influence sat at 8-49 for 1240 s of an intervene plan, 30 of it paid at each council, and the war on the leader (`pdec` why bk, r MissingResources) was declared only at g3210. A war other than the base-kill war waits behind the chest (`res` on its `pdec` row). Not a guard: the Influence is the war's price and the plan is the only reason to keep it.

**Stall clock while fighting** (`rules/strike.py` pass 2): an order army that `isFighting` on a Regroup / Engage march gets `lastSufficientPathMovementTime` = now every STRIKE_T s. A fight makes no path progress, and `checkRegroupOrder` cancels the whole order 5 s after the last step (killplan 71cad88c: Fremen's Liberates of Atreides villages at g2050, 2510 and 2940 ended `stop src checkRegroupOrder` ph 3 5-6 s after a micro `Attack` of an army of the column, 9 / 82 / 8 s after launch, never reaching Action). The cancel stays for a march that stalls outside a fight.
map `bkv` is the projection of the response; nothing else sets it. Kill time needed = the raw kill days
(`vplan` `kr`, map `vkdy`) x a factor: raw = damage days + assembly. Damage days = (the leader's main base life ratio + `VP_EXTRA`
per further active main base, Corrino has up to 2) x `VP_FULL_D` (a whole base at the measured campaign pace: `VP_HPS` hp/s
while hitting x `VP_DUTY` share of a go's days it hits; constants in victory.py);
assembly `VP_ASM_D` unless the campaign already runs. A running campaign's own measured pace (life ratio taken off since its
intervene began, after `VP_OBS_D` days; maps `vkt0` / `vkl0`) replaces the prior when faster. Fresh and finish: raw x `VP_SAFE`;
run (our response already is intervene on that leader AND its campaign left attrition, `bcp` >= 1): raw without assembly x `VP_KEEP`, lower than the start edge so ETA
jitter does not drop and relaunch it; asm (intervene held, campaign still in attrition / no phase): raw WITH assembly x `VP_KEEP` (nothing
has assembled or arrived: killplan 120610 held `run` 1700 s in phase 0, Pm / Da 0.27 against BC_POT 1.65). Under normal settings a fresh
intervene against a whole base needs the leader's real finish past (527 + 11) x 1.25 = 672 days, so it never starts against the
150-day hegemony finishes seen; the 120610 `kd` 2 is the killplan's KILL_DAYS_DIV 200. Healing of the base is not read. Each faction keeps its incumbent response,
target, fallback, next review time and the need (`route`, `kit`, `villages`, `market`, `vote`).
`vplan` is logged after the level is applied, so its `lvl`/`why` match; `kd`, `hp%`, `mode` show
the days needed and the case; `elr` is the leader's real finish, `imm` 1 within `IMMINENT_D`, `en`
the enabled-route mask, `soon`/`sd` the nearest finish with or without a leader, `sr`/`lim` its route and the limit
(`chlim`/`cnlim`) that bounds it. Deny stays military-free (the war counter of a money-limited CHOAM leader is `disrupt`, not deny).
**CHOAM stake** (`rules/choam.py` `_stake_buy`, one purchase verb): Corrino (CHOAM Manipulation: +0.5% unit power per 1%), Harkonnen and Smugglers (the best CHOAM factions, GENERAL) hold the first level line 10% (`CH_LINE_1`: Mercenaries, +2 Influence) and climb to the second, 30% (`CH_STAKE`: +15% army power, +200 max Influence; data `CMarket_Bonus_1` / `_2`), only while the WHOLE block to it is in the open pool, averages under `CH_STAKE_PX` and fits the free Solari (`the stake line` in `_stake_buy`; otherwise they hold the first line and rebuy dilution): shares between the lines return nothing, and killplan c98fb6e3 spent 24673 (Smugglers, 18.5%) and 12934 (Harkonnen, 12.8%) on a 30% target neither could reach, 17845 / 5153 of it above the first line, while Smugglers' intervene plan stood at `need kit` with Solari at the 400 floor for 2400 s; Corrino's buff is per 1% held, so it has no line; any faction whose nearest finish is CHOAM (map `bkrt`) aims at `CH_ROUTE_STAKE` 45% and, once its own finish estimate (`chfin`, the `choam` row's `eta`) is within `CH_BID_D` 6 days (`CH_BID_HYST` x that once on, map `chbid`), **bids**: target 50%, bought while shares are not above half of the total (strictly more wins, checked right after the crossing buy, so no margin for the next report's dilution), no deficit-days reserve, ceiling `CH_BID_PX`; a bid whose finish slips beyond the wider horizon drops back to the route stake. No deny purchase: a buy moves pool shares to us and leaves a rival's ratio unchanged (REVERSING "CHOAM market"), so it only helps against a pool-limited finish at the price of every share. Price ceiling: a lot whose average price per share (quote x price impact) is above the mode's ceiling (`CH_STAKE_PX` 200, route `CH_ROUTE_PX` 450, bid `CH_BID_PX` 1000; win > route > stake) is not bought (`price` row); only a successful `buyShares` spends Solari, so a dear or blocked market consumes no budget. Others buy nothing of their own (vanilla's surplus 20-lots stay). Every `CH_T` s per AI faction (never the human, never VANILLA_FACTIONS) more than one lot short of target x current total: `ChoamMarket.buyShares(5, f, null)`, the call vanilla's `checkCHOAMShares` makes (same `EReason` gate, same settlement). Budget: lot cost incl. price impact + `CH_KEEP_SOL` 400 + `CH_KEEP_D` 3 days of a negative net rate must fit in stock minus vanilla's reserved Solari (`sres`), so it spends only what vanilla has not spoken for; the spice tax is paid in Spice and is not touched. Dilution needs no state: the shortfall is measured against the current total on every pass (`keep` after the stake was reached once, map `chhit`). Rows `chbuy` (LOG-CONTRACT). `build_bkill_propose`
**proposes** (level >= 1 only): war on the leader and the coalition truce offers, as proposals the pair
decision (`pairs.py`) checks through `DiplomacyManager.checkDeclareWar` / `checkStartTrade` and acts on. Read `vplan` alongside `bkill` and actual commitments.
The log interval differs from the decision interval.

Compare the next credible scoring event, including tax and captures, against the time until a
counter takes effect. For a claimed denial, identify the specific action that delays the opponent's route
and check whether racing our own route would finish sooner.

Research requests: any rule asks for a development through one API in rules/research.py
(`post_research_request(owner, key, priority, deadline)`, `withdraw_research_request`); the next vanilla development
pick serves every live request one chain can satisfy. A key is an effect (any development on the faction's own tree that
grants the attribute; a replacement without it, Atreides' Proud Liberator, is no source) or a tree slot. Rule: a request
is feasible only if the faction's unresearched chain (its actual Knowledge speed, minus progress already made) fits before
its deadline; the highest priority feasible request gets +RR_W on its target's score, requests whose target lies in the
same chain are served with it, the rest stay live. An effect any researched development already grants counts as had
(bonuses are not stacked). Withdrawing or lapsing (RR_TTL) one request changes nothing for the others. Vanilla's queued
chain is never touched and with no feasible request vanilla picks alone. The first owner is the base-kill campaign: at
plan level 2 it requests Siege Incentives due the faction's kill days (`vkdy`) / 1.5 before the leader's real finish (`bkd`), priority
RR_P_CAMPAIGN. A second owner, `route`, is the faction's own objective: while it has a victory response (lead, accelerate, or a coalition member's intervene / disrupt / deny; 590cda3d: Harkonnen sat flat at 21-23k for 1800 s under intervene while its route request and Annex focus were off) and its own finish route is Hegemony
(`vobj`, `bkrt`) it requests cheaper Annex due after RR_ROUTE_FRAC of its real finish ETA, priority RR_P_ROUTE, from the faction's OWN
source in this order (`ROUTE_ORDER`, each only while not yet had): Local Dialect Studies (Faction_Outpost_Cost_MRatio, every
Annex cost x0.85, T0; replaced without it for Smugglers, Corrino, Vernius), Outpost Logistics (Outpost_NumberCost_MRatio,
owned-village term x0.7; replaced for Atreides and Smugglers), Atreides' Embrace Culture (PeacefulAnnex cost x0.8). Smugglers have
no generic Annex discount (Aegis of the Underworld only zeroes the Pillaged penalty): `tree`. Atreides have no main-base
damage development (Proud Liberator replaces Siege Incentives): the campaign request reads `tree`; that is the data, not a resolver gap.
A third owner, `passive`, under the same route predicate asks for the development that unlocks the Crafts Workshop (`Key('unlock', ...)`,
`Unlock_TBuilding` in the faction's effective tree: Valuable Trinkets; Harkonnen's Symbols of Authority behind Instill Fear and
Monitoring Networks), priority RR_P_PASSIVE (under the campaign's, over the route's), no deadline: workshops pay Hegemony without Authority
(590cda3d: Harkonnen's Symbols of Authority started g4559, `vheg` `p` 0 all game, while Fremen's workshops gave `p` 1140-1368). The
econ score adds CRAFTS_BONUS to a Crafts Workshop pick under the same predicate (`esteer` why `passive`): the pick sat refused at a full
special village for 1000-1800 s (`bstall` r 157) until it beat the building vanilla would replace.
A fourth owner, `defend`, asks for the unlock of the Command Post (`Key('unlock', 'Main_Command')`: the Military T1 slot, +5 CP and the building, +10 CP; Atreides' Post-Trauma Reintegration, Ecaz' Logistical Flourish, Vernius' Guild Collaboration) while `own_base_siege` holds (below), priority RR_P_DEFEND (100, the scale's survival), no deadline.
No request: vanilla's choice stands. Research costs Knowledge speed only, so a capture waiting for Authority never holds it. `rsteer` logs one
row per pick change (f, why none/tree/have/nospeed/late/pick, pick, req owners mask, n chain left, eta%, dl%). `rdev` (observer, every
faction) logs the engine's own research start and completion (act start / done): see docs/TESTBED.md "Research request row".

### Campaign target

Each faction has its own campaign target; no State-wide leader feeds a campaign. The enemy faction is the faction's
victory decision (`vtgt`, written only by `victory.py`), read through `common._bk_target` (level >= 1, else none). The
exact base is `bkstate.camp_base` (map `bcb`, bound by the campaign pass; generation in `bcgn`, logged as `cg` on the
`bcamp state` row): the base holds while it is still one of the target's active main bases, otherwise the target's main base.
A Corrino base that falls therefore starts a new generation on the next base and the target faction stays alive; the
faction's own wave state of the old base (`bcdep bcdepw bcpw bcl bcdr bcgt bcsw bcswt`) is dropped at the rebind and no other
member's state is touched. Readers: rotation (`rotate.py`) and the strike's campaign group (`strike.py`) take the bound base;
`_bk_partner` (fac's own target; e publicly at war with it and not with fac) and `_bk_split` (another faction publicly at war with fac's target) read war status only, never another faction's plan level or target. A shared estimate counts another faction only by public war status (at war with the leader, not with us) and its explicit posts: M by where its armies stand, P / Pm by its own posts (`bcpo` / `bcpq` with `bcpot` / `bcpob`, fresh within `BC_D_FRESH`, for the same base; no read of its plan level or target), and the base-bound sums use `bkstate.same_base` (the ring's
`bcgpr`/`bcgpa` sums, kit posts, wave counts, the staging-bearing check, the live-raze hold). D and M readings already carry
their base (`bcdb`, `bcmmb`). One major assault per faction: a faction binds one base at a time. The bound base (`camp_base`, fallback
the target's main base) is also read by the foothold test in `annex/scoring.py`, the base-kill op casts in `opsbrain/casting.py`
and the raze retreat holds in `heal/retreat.py`. `get_mainBase` stays where it means a faction's own or an order target's main
base (`doctrine.py`, scoring's DMZ home distance, retreat's order-target test). `peace.py`/`dmz.py` partner tests go through
the pair stance (`pairs.py`, public war status against our own `_bk_target`).

Kill close outranks switching (`victory.py` `VP_CLOSE` 0.25): when the consensus leader changes while our incumbent intervene stands on another faction whose main base is at or below that life ratio, we are still at war with it and the rest of its kill (life x `VP_FULL_D` x `VP_KEEP`) ends before the new leader's real finish `elr`, the target stays (`vplan mode close`); `el` / `elr` / `rl` stay the new leader's, and a kill that does not fit hands the plan back to the consensus leader. `build_bkill_propose` reads the faction's own `vtgt` (not `bkl`), so the war and truces stay with the held target. Never fired in any archive (no base fell under 0.66).

Campaign reach (maps `bcrr` / `bcrrt` / `bcrrs`, posted by `bkcamp/phase.py` every pass at level 2): `bcrr` = Pm / (entry bar x Da), `bcrrs` = since when it read under 1 with the campaign in attrition (restarts after a gap in the posts). Information only: `vplan rch` is the fresh post (-1: none) and `ru` 1 marks the kill forecast (`kd`) unreliable while it reads under 1. It never changes the response or the level (user: no faction kills a base on the first try, so nothing may stop base-attack behaviour; the attrition campaign at level 2 already takes the leader's villages at `BK_ATT_PRESS_R` while the base is out of reach). A reach-based rejection was built and removed on that rule (0608494).

Kit wait release (`bkcamp/phase.py` `kit_gate`, `BC_REL_K` / `BC_REL_BACK` / `BC_REL_ETA`; `bkcamp/muster.py`): while the go waits only for the kit (bars met, no kit started, no anvil, not urgent) and the wait has more than `BC_REL_BACK` s left and the soonest Landsraad 2 member's kit ETA (`kit_eta`, below) is over `BC_REL_ETA` s, the staging muster claims only this member's share of 1.2 x the go bar (`relq` = Da x 1.5 x 1.2 x Pm own / Pm); its other armies stay unclaimed (`bcamp release`, `kitwait` `rel` / `rq`) and serve its own Annex / raid / discovery / defense asks. Capture / foothold-backing musters keep every army. When the release ends (kit started, ETA under `BC_REL_ETA`, wait near its end) the muster claims them again, out of the order they took (map `bcrl`, 600 s), before the go starts.

Kit ETA (`opsbrain/designate.py` `kit_eta`, posted with the Landsraad 2 post, map `bcin`): seconds until the member can pay Defense Breaches: the engine's quote (`getMissionCost`, Intel and Solari) against its stock at `getCachedResNetProd` per day (30 s a day), the longer of the two; 1e9 when the op is not offered, locked, or a missing resource has no income. The kit wait (`kit_gate`) lasts `BC_KS_KIT_WAIT` only while the least ETA among fresh Landsraad 2 members plus the muster's elapsed time is within it (else `BC_KS_NOPREP`); the preparer (`kit_preparer`) is the Landsraad 2 member with the least ETA. Replaces the fixed `BC_KIT_INTEL` 300 Intel bar (340fe11) and the most-Intel pick (30c9fd9).

Anvil (Plan B, `bkcamp/phase.py` `BC_ANV_NL`): in the muster, when this member's strike window is open (`bcdao`: Da under half its running median for `BC_WIN_T` s) and the leader keeps at most 2 armies at home (`bcwnl`, posted by member.py), the go skips the kit wait and the 20 s change hold once the usual reach / ring bars pass (`bcamp act anvil`). The window alone is not enough: killplan 132825 g1075 read Da 343k vs median 815k with `Larm` 9.

Commit bar `gm` stays the strongest member's arrival-tested M (not the sum): the sum would raise the bar for members whose M passed the gate at the muster but never arrive (122247: Harkonnen `skip busy`), and the late arrivals are already waited for by observed power (`ks_bw`: ring + `rsarr`). `kstrike` / `gather` / `kabort` rows carry `Msum` (the fresh sum of the members' posted M, was `Ms`; each posted M already counts the partners' armies by position, so it counts them once per member and is no coalition total: the coalition's M is `M`). `vplan kr` 0 = the kill was not evaluated (lead / accelerate); the 0-2 values of 134810 are the testbed's `KILL_DAYS_DIV` 200 (538 / 200). `vheg td` is days to the tax floored in the log: `td 0` is the last day before the tax (the report date advances at the date itself, `SpiceReport.regularUpdate`).

Annex holds yield (rules/annex/hold.py, rows `ayield`): a dearer target the faction saves Authority for stands only while its missing Authority arrives
within AHOLD_SOON s at the net production (`authority_eta`: (cost - stock) / `getCachedResNetProd`). Cheaper first is never slower when both get taken (Fremen g2184: Ulval c 87 now,
then Kul 139 - 14 left = 125 short, ~460 s; Kul first at 47 short ~180 s, then Ulval 87 short ~320 s: ~490 s) and the neutral +800 Hegemony lands at once (user: Hegemony jumps
when a village is annexed). (1) Ring hold (valuation.py: every non-ring candidate is dropped while an uncontested ring is in progress): lifted when the best ring village is
farther than AHOLD_SOON and another candidate scoring at least AHOLD_SCORE x its score costs no more than the stock (choamcouncil 20261218-011037: `ascore` hold 9-10 had dropped Ulval,
s 374-392 against Kul 276-294, for ~180 s). (2) `goalhold` keeps a goal target; for the faction's own focus (goalfx rev 0) it does not while the target is that far, so the
`aswap` walk (top 3, then the best affordable after ASWAP_WAIT) takes an affordable one; an external goal (rev above 0) keeps its hold; a focus paid within the window stays.
`ayield` (f, why ring / focus, tgt the dearer village, to the affordable one (ring), c the dearer cost, eta s, au stock) once per ASCORE_T. No lock-out: the focus record stays and
returns to the top once the cheaper village is taken. Atreides g1570-1698 (Tuo c 168-188 over Birnin c 142-158) was not this hold: `aswap` ran (g1570, g1600) and Tuo became affordable
at au 168; the 100 s without any Annex launch row (first `space` g1672) is the launch path.

Annex focus: under the same objective (`route_objective`), rules/annex/focus.py gives the faction one village to lean on in
its Annex scans, through the external capture goal's hooks (`goalfx` record rev 0, weight AFOC_W, expiry AFOC_TTL, `goalhold`
Authority hold, the goal sweep that ends it on ownership). It takes the best valid candidate, keeps it while it stays a
candidate and the objective stands, never touches an external goal, changes nothing on a scan with no candidate (a supply
block) and, when its village is no candidate while others are, drops only that record and takes the best one, except while
a siege of ours launched on it (map `alaunch`) is less than AFOC_TTL old: vanilla scores a village with its own launch running as
no target, so the record stays unrefreshed and the goal sweep logs `gfx` done (captured) or expired; likewise an enemy village while the scan's list holds no enemy village (vanilla's tryAnnexation shuts allowEnemy when aggressiveness is below the Annexation requirement, and that value moves scan to scan: the list is then the neutral villages only). Its Authority
wait clock (hs / hq / hx) is kept across refreshes. Row `afocus` (st, why, sl, tgt, sc, lt). Hegemony finish verdicts: the victory
pass owns which captures count (per slot `vhu1`-`vhu3` village uid, `vhs1`-`vhs3` verdict: 1 counted and saves days, 2 dropped,
3 counted without a saving, next to the landing time `vhc1`-`vhc3`, its value `vhw1`-`vhw3` and the next payable tax time
`vhtx`) and the focus only reads them. The estimate scans neutral and enemy villages (not ours): the siege takes 1.5 days
on a neutral village, 6 on an enemy one, and a village in a special region (region aiWeight >= 20, as the Annex value) adds
1000 Hegemony; a verdict is 1 when the finish without that capture alone is later. A new focus takes the first valid candidate
of a verdict-1 slot over the best score, one landing before the faction's next payable spice tax first (why heg, sl slot,
lt landing game time, tx the tax time); a kept focus chosen by score (sl 0) is replaced the same way as soon as such a village
is a valid candidate (drop why swap, then set why heg). No capture gets a verdict once the finish is already reached without captures (every capture would read late): the focus then follows vanilla's best. A dropped village is never picked again in the same scan. A verdict-2 village is skipped
by the scan and an own focus on it is dropped at once (why late), so the faction never waits Authority for a capture that
misses the finish. No verdict: vanilla's best (why score). No Authority reservation was added: the only spenders besides
Annex are one-off treaty fees (10 each) and the -10% income per economic treaty, Sietch pillage (40) and ops; none is an
Annex competitor the mod schedules, and the focus record's own `goalhold` already holds the wait. The hold ends when its
Authority shortfall has not shrunk for GOAL_HOLD_MAX s against the last reading (a rise after Authority went to another
Annex is a new saving, not a stall).

**After an elimination** (`State.losePlayer`; REVERSING "Elimination"): the dead faction stays in `State.factions` with `get_mainBase`
null, its diplomatic statuses unchanged (still `War` with everyone it was at war with) and its Influence unspent, so every reader that
walks the factions treats a null main base as "not standing" (the convention of `bkill`, `pairs` `aimod_pdec`, `choam`, `council`, `trade`,
`tradegoods`). The survivors re-plan with the existing rules, nothing new is tuned:
- `bkill` observation: the dead faction's finish, route and ETA maps (`bke bkd bkrt bkdh bkdc bkdg`) are removed, never left as a stale
  reading; it is neither a contender for the nearest finish, the hegemony top nor the CHOAM / Governor threat. A sitting leader that is
  eliminated leaves the seat at once (`bkill act gone`, tgt = its kind; no `LEAD_CONFIRM` hold, there is no leader to keep); the next
  leader is chosen by the rules above from the factions standing (late gate, `LEAD_RATIO`, clear late hegemony lead, imminent finish),
  and only that new candidate holds `LEAD_CONFIRM`. Meanwhile `bkl` is empty, so every decision reads none: level 0, `vtgt` removed,
  the campaign pass ends at `_bk_target`, the proposals stop (no war or truce is proposed for a dead leader), `cnobj` / ballots read no leader.
- Campaign state of the dead base is not swept by a pass (no member pass reaches it once the target has no main base): the march
  records on it end in `march_member` (the base is no active main base), `camp_base` of the next target takes that leader's main base
  under a new generation, and the per-base maps of the dead base are never read again (every reader keys by the live bound base).
- Council: an eliminated faction keeps its Influence but casts no vote, so it is no opposing vote in the reserve sizing (`cnyl` loop)
  or in `van` / `pl` of a Diplomatic Congresses ballot (`cvs_z` loop).
- Its villages become neutral (Devastated, `Village_Devastation_Days`), so footholds and annexes of them follow the existing neutral
  and Devastated rules (`bkcamp/muster.py` skips a Devastated village); its zones become unowned; its CHOAM shares go back to the pool;
  its Landsraad charters end (`removeActiveCharters`): readers of the Governor charter read none.
Live check: after `Player lost <faction>` a `bkill act gone`, then (when a leader emerges) `bkill act leader` and `vdec` rows of every
survivor naming it; no `vplan` / `vdec` / `bcamp` / `pdec` row names the dead faction as `tgt` or `to` after the `gone` row.

### Base-kill campaign

The campaign uses direct commands and a shared strike against the main base.

- **Contact on the march (`rules/leave.py`, `aimod_leave(a, e, d)`).** One decision whether contact warrants leaving the route
  or the siege; the campaign sets the destination, the existing owners dispatch. Callers: the en-route strike (start, each
  joiner or recruit on its own route, every refresh: a negative verdict ends it `why route`, stopped to the march unless a flee
  or emergency Move holds it, the siege's `bcds` / `bcdsb` and the move throttles cleared so the next pass resends), micro's final
  ArmyFight target (after the focus substitution, and the old-target stickiness), and the raze's return to the siege (a wave
  member's fight target is judged by the same call; a structure target keeps the attacker's distance test). Verdicts: fire from
  where it stands (within `LV_FIRE_R` or shooting that army), block (the enemy is no farther from the destination than the army
  and the detour still reaches the go's strike window, due + `BC_KS_GATHER_MAX`), wave engage / chase (`BK_ENGAGE_R`, unchanged),
  behind (refused: a scout at the tail does not pull the front back), late. The siege owns a wave member within `BC_DR_AT` of the
  base: the strike never recruits it. Tightens the old `STRIKE_R / 2` slack of the strike's "on the way" test (Harrekh, 12 armies
  lost) to none, with the fire exception. A rotated army released to rejoin waits (`skip why crossing`) while `aimod_unsafe`
  reads its walk to the base as 2 (past an at-war village with power: killplan 203635, Fremen 25096 at Arslulah). Arrival by power
  (`go.py gr_ar`, `arr`): an army through the gate counts only if its remaining zone route at `CONTEST_SPD` ends before the strike is
  decided and its remaining route shrank within `BC_ARR_PROG_T` (maps `bcgrl` / `bcgrp` / `bcgrs`); before a due exists the old
  600 radius stands. Rows `divert` (f, a, act refuse / start / end / back, src strike / micro / focus / stick / raze, go, tgt, k verdict, why).

- **Cease Fire on the base's zone (`bkcamp/cfhold.py`, `opsbrain/bkjam.py`).** Atreides' Cease Fire (90 s, `TCeaseFire` on the zone) makes the
  base, its guns and every army in the zone unable to fight (REVERSING "Cease Fire"); the go's ArmySiege ends at once, so the stack would idle on
  enemy ground (supply drain) while `kspent` (no damage 60 s), the bad trade (wave armies gone, no damage), the plateau timer and the go cap read
  the block as a failed try. In phase 2, while B's zone carries the trait, every member pass first stands the go's clocks still: the planned
  arrival `bcgdu` = the block's end (`_op_left`; the ring's decide / plateau / timeout clocks and the cap count from it), `bcsdt` / `bcsdh`
  refreshed with a strike committed, `bcsbd` and `bcsgu` cleared, `bcsat` refreshed: no re-arm, no regroup, `kspent` / `kitend` never
  count it; phase, membership and the strike markers stay. While `left` exceeds the member's stack walk (`bcget`) the pass is the
  muster's part (`mu_start`, as a go member with no reachable army): armies walk to our staging structure (no-drain ground) and refill, and the
  foothold / stepping-stone capture runs (the village pivot). At `left` <= the walk the go resumes (`cfh` false) and every stack walks back, so
  it stands at the ring when the block lifts and the direct raze re-sends at once (the base keeps first call). A recast raises `left` and holds
  again. Smugglers with Communication Jamming held jam the base's zone once the go is live (`opcast` op MCommunicationJamming why `cfbase`):
  the jam removes the trait, the next pass finds none and the go runs; the defender cannot recast for the jam's block. Row `cfhold` (f, tgt,
  left, walk, choice hold / resume, st = strike committed), once per member per 20 s. Nothing here ends or weakens the campaign.
  The pull-back: a marcher holds P_RAZE (`_claimed`: no ask under P_RAZE takes it, whatever its claim stamp), so the muster's own P_RALLY
  claim was refused and the army would have stood on enemy ground for the whole block. Under the hold the muster (`muster.py`, `cfm`) renews
  a protected marcher of this go at P_RAZE (`_claim_member march=`: the assault's priority, a tie to free; a refusal ends the membership as at
  the ring) and walks it to staging by the Patrol (a new doAction replaces the idle ArmySiege, REVERSING "ArmySiege ends"); the refill gate,
  kit release, spare and stamp tests, which would leave it standing, do not apply to it (the walk to our staging is the refill). Its march
  record (`bcmg` / `bcmb`) is never touched (the go's time does not change under the hold), so at the resume it is still a member of the same
  go: the ring march only renews it, and `_march_admit`'s route gate applies only to an army that lost its membership. Nothing else sends it
  back: the direct raze / waves / strike commit sit in the go's part, which a held pass does not run (the muster ends the pass). No staging
  structure: no hold, the go runs. Unverified live: the walk's length against `left` (the walk `bcget` is frozen at the departure) and that
  the jam is accepted on a main-base zone.
- `bkcamp/numbers.py` combines fresh readings for the same base. Before the go, mustered power M
  leaves out armies the dispatch would refill first (below `BC_DEP_LIFE` / `BC_DEP_SUP`), the same refill test the
  ring march uses,
  and armies the muster cannot take. The muster's entry (`bkfree` in behave.py: `build_free` at `BC_DEP_LIFE` /
  `BC_DEP_SUP`, the campaign's own refill floors, not vanilla's 0.9 resupply trigger) claims every army above the floors, and the
  claim holds it out of vanilla's Resupply (heal/picks.py) down to the starving / dying exits: one owner per side of the floor.
  One that is neither `bkfree` (no order but Patrol, no higher claim) nor already the campaign's (claim renewed within
  `CLAIM_TTL`, still rallying) is on a vanilla heal trip or in
  another mission, so it is in P, not in M;
  from the go on an army the campaign does not hold (no `bcmc` claim within `CLAIM_TTL`) faces the same two tests, since the dispatch skips it the
  same way, and the wave's own armies count as they are (a hurt wave must not end its go by shrinking M). Separate total defense D,
  gun cover Dg, estimated field defense Da (floored), potential P, mustered M, nearby Mn and
  power actually on the ring. A partner's report can already include our armies.
- `phase.py` moves through attrition, muster, go and regroup. Normal potential and muster
  comparisons use Da. The entry bar (BC_POT) and the muster exit (reach under the go bar, after `BC_COMMIT`) read the reachable
  potential Pm, not P: the armies of members with a staging point or already within BC_MUSTER_R of the
  base, through M's refill / free-or-claimed gate (a member without a staging, refilling or busy armies
  never arrive, so a muster they could not fill returns to attrition). The go bar reads the same reach, max(Pm, M) >= BC_KILL x Da
  (the go marches every ready army to the ring and its plateau / floor abort judges the arrival; a go on M alone would hold musters forever), and M >= `BC_GO_NEAR` (= `BC_KS_DA_K`) x Da must already stand in
  the circle, so a ring's worth is mustered. The bars are 1.65 / 1.5 x Da only for a leader outside the hegemony race; a leader at or above `BC_LATE_H` (`bkill.LATE_HEG` x `LATE_KEEP` = 18k: the 20k -> 30k window the game ends in) or within `BC_URG_ETA` days of winning takes the thin pair `BC_POT_URG` 1.2 / `BC_KILL_URG` 1.25 (`phase` rows `late`, `kp` / `kk` = the entry / go bar in force; `state` rows `kp` / `kk`). `urg` itself (kit wait, trade re-arm) stays the last-days flag. Why (killplan 20261217-201717, user 2026-12-17: players plow through with one big stack, strikes start early and repeat; no faction kills the base on the first try and the damage is permanent): the leader was marked g1270 at 21.6k (ETA 146 d) and the 1.65 bar held phase 0 to g2930 with P 2.5-3.5 Da, because Pm is only what can walk to the base: Smugglers' 0.5-0.9M and Harkonnen's 0.3-0.4M were `gfar` all game (the foothold chain is Authority-bound: `footx` why 4, au 40-220 against `cm` 170-295, one Annex per ~1000 s) and the reachable Fremen sat at Pm / Da 0.14-1.5 (the 20 s hold never held). The one strike of the match (Fremen ring 514k, g3150) took the base 99 -> 85, so a strike under the one-go bar is progress, and the ring's own floor is 0.3 Da. This overturns the normal pair for the hegemony race only: the 1.5 / 1.65 pair (baseline; d5ed795 -> d06315d moved the entry and go bars onto reach, not their size) and BC_URG_ETA's last-10-days rule (match 2026-10-24 18:00: "better a thin go than a leader's win") are unchanged; the new evidence is 190306 / 194621 / 201717 (phase 0 for 1000-2100 s each at P >= 1.5 M) plus the user's guidance. Defense Sabotage (-30% turret power) and Defense Breaches (x1.5 damage to the base) act on Dg and the
  base's life, not on Da, so no bar before the go credits them; the Breaches gate (`kit_gate`) already holds the go for them. Supply Drop
  credits only the arrival projection. The muster exit is the go bar itself on the same reach (max(Pm, M) < BC_KILL x Da, after the
  commit time): an exit bar under the go bar (it was 1.3 Da against 1.5 Da) leaves a reach where the muster can neither go nor leave,
  and Da moves +-20% inside one muster (killplan 050843). The late parity check uses full D. A struck base scales the entry, go and exit bars by sqrt(life ratio)
  (`phase` / `state` rows `kp` / `kk` carry the bars in force): damage ~ N^2 (REVERSING "Base-kill arithmetic"), the law the strike's ring bar
  already follows (`kmk`, 1ecb7bb), and the damage is permanent, so the second and third go need fewer armies, all three bars by one factor (no band between
  go and exit, killplan 050843). Killplan 203635: base 48 % after two strikes, Pm 640-880k against a 745k bar (1.25 Da, unscaled) for ~200 s while
  the wave's survivors healed; the scaled bar (0.87 Da) holds once M stands in the circle. Check urgency, kit availability,
  the commitment period and timed exits before attributing a transition to a ratio.
- Feasibility reading (`tools/bkreach.py`: `need`, `gfar`, `footx`). The entry bar needs BC_POT x Da of reachable power Pm, so
  `need` = BC_POT x Da / P of the members' total power must pass the arrival gate. Killplan 125641 (Da 0.55M, P 1.73M) needed
  0.53-0.64 and entered on spikes of 0.35-0.5; 132825 (Da 0.81M, P 1.81M: the leader's army 1.47x) needed 0.74-0.81 against
  a gate-admitted 0.13-0.17 and never entered, so the same code gave go / strike in one match and phase 0 in the other.
  The gate was right, not a projection bug: Harkonnen's staging (Walgah) stood 830 and Smugglers' 800-1200 from Arrakeen, the
  walk off our land costs `SUP_U` 0.35 per unit (290-420 supply) against a max supply of 65-440, and a Supply Drop credit
  only lowers the floor to `DR_HOLD_SUP` and ends the leg 60 out, which does not make a 700-unit walk affordable. Only the
  Fremen (staging within 350, `footx` why 3) arrive. What brings the others in is a foothold, and every candidate of the
  Harkonnen / Smugglers pick was refused on the Annex cost (`footx` why 4 with `ncost` = `nc`, 84 of 87 rows: Authority
  16-270 spent on neutral Annexes first; the Annex scoring owner, `rules/annex/`, not the campaign). `pmx` `gfar` is the part of Pm counts an army that fails only the current-supply arrival gate (passes at max supply, life >= BC_DEP_LIFE; `pmx` `sh`): it arrives once resupplied, and the go's dispatch / arrival sync still send only what is ready (M unchanged). Killplan 165117: with those armies out, one member's Pm share swung 31k-460k (Smugglers) / 0-312k (Harkonnen) between rows 60 s apart at a steady P of 1.46M, under a 1.5 x Da go bar whose 20 s hold every dip reset; d5ed795 introduced Pm through M's gate.
  `gate` refused even at max supply; the rest is supply short now. A base the coalition cannot reach stays in attrition by
  design and the leader's villages are the denial (§5b); the denial's refusals were right there too (Fremen `weak`: ready
  power 0.62 of the bar at the median, the leader's stack at Ulval answers in ~65 s; `ready`: no army within 1.54 x supply).
  `leaderpress.py` takes the leader from the `bkill act leader` rows (it named the most raided owner, Fremen, before).
- Denial reading (`bcden` time / `bcdnk` need, posted by `bkcamp/muster.py` every pass; read through `bkstate.denial_need`, fresh within
  `DEN_FRESH`). Posted when the member's foothold / step pick ended with every candidate refused on the Annex cost (`footx` why 4,
  nc = ncost), or its capture runs, and the cost fits `DEN_AUTH_CAP`, the leader's finish is `DEN_MIN_D` days or more away and Also posted when the pick ended on the power test (`footx` why 5, `nc` > 0), for the cheapest candidate's cost `ca` (killplan 221611, Harkonnen: Tuo-Al'mah why 5 g2765-2800 at au 292-301 vs cost 202, the reading was dropped, a vanilla Annex of Tuoin (g2772) was charged -131 at g2826 and the capture was cost-bound (why 4, au 171 vs 218) until g3015; the same run's Qadlulah Annex, ordered g2649 at au 500 while the only candidate was untargetable (`ub` 1, Tuo-Al'mah Just Freed g2130-2730 after Fremen's Liberate), was charged -215 g2704-2734; an untargetable candidate (`ub`) whose block is temporary now also posts it, see below). The why 5 rows' `nf` was 1-3 of 15 armies and `rf` 0: the refusal is the bar (`pn` 394-802k: Atreides' home armies within 250 of a village 313 from Arrakeen) against our free power (`pb` 372-449k), not our own claims.
  the missing Authority comes in at our production within `DEN_SAVE_FRAC` of the days to that finish. Supply Drop: both the step-2 lock and the `sdrop-trip` lock take only the leader's village or the foothold capture while it stands. It never touches the muster, go
  or strike: no phase, bar, gate, ring or claim reads it, so a base attack is exactly as reachable with or without it. What it changes
  is where the scarce means go while the base is out of reach (user: take the leader's territory when the base can't be attacked, never
  at the base attack's cost): (1) `annex/scoring.py` drops neutral Annex candidates dearer than `DEN_CHEAP` x the capture's cost and
  beyond `BUNKER_R` of our main base (own defense / economy stay), scores the leader's own villages x `DEN_LEAD_W` (not BK_ANX), logs `bkden`
  (`rd` 1: the reading's need). Race reference (killplan 20261217-231522, Atreides won at 30k g4406; Harkonnen / Smugglers level 2 from
  g3400 / 3430 with their own finish 84-129 days against the leader's 36): the reading lapses by design when the missing Authority
  cannot be saved within `DEN_SAVE_FRAC` of the finish (Harkonnen g3790: au 185 vs `cm` 309, 20 days at its income against 18 allowed),
  and the released Authority went to Gdak (g3789, au 190 -> 67) and, in g3264 before the reading, Hal-Al'fir (377): Annexes that only fed
  its own score, with no leader village in reach (`bkpress` soft 0, `as` 36-115 of `ar` 72-130; nearest leader village 224-403 from its
  land, `sdm`). With no fresh reading a level-2 member at war with the leader keeps `RACE_REF` 275 (a foothold's cost) as the need: the
  same drop (`rd` 0) with the exception that an Annex we can pay and still hold `RACE_REF` stays. Overturns the release half of 6c0e8e9's
  lapse for neutral non-stone Annexes of a coalition member (the d90e006 own-route growth stays for level 0 and for what the reference
  leaves affordable). Reach reading (`bks.FOOT_REACH` `bcrch`, killplan 20261218-000633, Atreides won g3698): Fremen's pick ended `footx` why 3
  (staging within `BC_FOOT_NEAR` of Arrakeen: no foothold to buy) on all 39 rows, so it never priced one, `RACE_REF` stayed its need
  and the drop took 6-11 neutral Annexes per pass while Authority climbed 72 -> 452 (one village in 2700 s, five went to Atreides).
  The muster now stamps the reach on why 3 / 1 (cleared by a priced pick why 4 / 5, a running capture or a rebind); while it stands the
  Annex drop does not run for that member (need 0: the base is reachable, the Authority goes to the leader's villages / own Hegemony
  through the normal scores). The exception "an Annex we can pay while still holding the need stays" now covers the reading too
  (rd 1; was rd 0 only, 2d945da): Harkonnen at the 500 cap g2520-2760 (reading need 215, why 5) lost 6-8 Annexes per pass that left
  285+ above the need. A cost-bound capture (why 4, au under the need) still holds everything dearer than `DEN_CHEAP`. Raid: a plan member (`_bk_target`, level >= 1) pillages a neutral village only when it is a step toward the leader
  (nearer to a leader village than our land; row `raid` skip why `race`): Smugglers' Aldalus g3740 (449 from Atreides against 403 from its
  land) is dropped, Sand-fir / Run-riyah (365 / 292) stay. A Pillage of a leader village is no denial (it keeps the village owned and its
  Crafts Workshop running, REVERSING "Crafts Workshop reading"; the Devastation blocks the partners' Annex / Liberate 20 days): the brief's
  "Pillage costs it Hegemony" is false, so denial means Annex / Liberate only;
  Built: the leader's village is never pillaged. `strat.py` press mode: Annex in reach and payable, else Liberate when available and payable
  (logged `mode pillage`, i.e. not annex), else no press (was Pillage); `raid.py` launches a Liberate on any village of the plan leader
  (pressed or not; none available: skipped); `annex/scoring.py` drops vanilla Pillage candidates of the leader (was x BK_PIL 0.4). Overturns
  the baseline's "Pillage still possible when it's the only choice". Killplan 20261217-231522 Harkonnen's four `mode pillage` presses on
  Tuo-Al'mah (g3860 / 4030 / 4170 / 4370) all ended `raid` refuse / `strat` drop why `weak`: `H` 207k armies + `C` 115k turrets + `Mi` 41k
  militia against `M` 63-80k, our READY power (`n` 1 of `nr` 13 passed the supply budget `raidsup`; S 374k total). The test compares the
  force that can actually go, so refusing is right; the press pick should not post a target whose ready power is far under it (it holds
  nothing, 10 s age, so no cost beyond the churn).
  Built (readiness): `strat.py` pick, a leader village out of Annex supply range (raid-only: Liberate) is a target only when
  `m` (our ready power + cover, the sum `_launch_ready` / `raidsup` admit) + the credit of the members PRESSING it (`joint` t_true,
  as raid's launch) >= `h` x `RAID_OWNED_FAR` / terrain (raid's whole-side test; its local gate is stricter and not separable from `h`,
  so only certain refusals are removed); else it waits (`bkpress` `wr` counts them; no retry block) on our ready armies (supply refill,
  life, the campaign's release) or on a partner pressing that village. The soft test's credit for members that press nothing is
  unchanged for the ranking. Churn cost read in 231522 g3860-4390: none beyond rows: the doomed press held no army (no order, raid
  refused), blocked only its own village for PRESS_RETRY, and was the only soft village in the pass (`bkpress` soft 1); the credit
  came from Fremen's posted 615k (jp 249702 = JOINT_W x), whose own press never started (its top Annex choice was Tuo-Al'mah, akeep).
  Level-1 disrupt window (choamcouncil 20261217-233212, Atreides 24.5k -> 30k g1630-2413; no `KILL_DAYS_DIV`, `vplan` kd 672 / kr 538: the kill
  is rejected, plan `disrupt` need villages, level 1): the three members did nothing for 783 s because (1) `annex/scoring.py`'s village-reach
  steer and the denial / race reading are level-2 only (`lvi < 2`), so at level 1 no `bklv` / `bkden` row exists and no stepping stone is
  scored (OPEN, annex owner: the "kill rejected, take villages" plan is the one that needs the steer); (2) `bkpress` front 0 / soft 0 /
  `ay` 0: every army in reach fails `raidsup` (`as` = `ar` 99 / 99, `am` 0: out of reach even at full supply, `sdm` Fremen 231, Harkonnen
  494, Smugglers 687); (3) Fremen's Annex scans did pick leader villages (Ulval s 44 c 69, g1753) and `sfc` refused them: ours 413k vs
  theirs 736k (right: the stack is at home); its focus boosted neutral Lambu (sc 255) and its Annex of Rab-mur died 3 x on
  InsufficientSupply (`wfail` sup 84 vs min 99, g1813 / 2235); Authority sat at the 500 cap. The `ArmyFight` orders g1770-2410 were local
  Defense / Military fights on armies of no owner (`tgt` k null, x 1540-1557 beside Harkonnen's land: renegade raiders), not on Atreides.
  Built (raid.py, `CAP_RAID_W` 0.5): a neutral village among the leader's counted captures (`vhu` / `vhs` verdict 1 or 3) ranks 0.5 x nearer
  in a plan member's (level >= 1) raid pick at any leader ETA; its Pillage leaves it Devastated = Untargetable 20 days, so the leader cannot
  siege it (Birnin / Tab-Al'nun would have been denied if a member's ready armies reached them: Smugglers pillaged Run-riyah g1960-2068,
  ~280 away, 10 armies). Reach is still the supply budget; nothing here touches the base campaign's holds.
  Consequence: the first mover needs its own ready force (the joint credit no longer starts a raid-press alone); overturns the pick half of
  ad53a48 (joint reach) for out-of-range villages: its evidence (killplan 090152, solo presses dropped `weak`) is the same failure.
  (2) `annex/valuation.py` holds the best candidate when it is the leader's village, short of Authority by under `DEN_HOLD_GAP` of its
  cost and the shortfall comes in within `DEN_SAVE_FRAC` of the finish (no swap to a cheaper neutral, like the pressed village);
  (3) `strat.py` gives the free Supply Drop's reach (`SD_ZONES`) only to raid.py's scan (`rscan`: leader villages), not to vanilla's
  Annex / Pillage pickers, and `sdrop.py` locks the drop only to an order on the leader's village or our foothold capture. Why this is
  the better use: a leader village taken (Annex, or Liberate, which leaves it neutral) removes its `ControlledRegions` level from the
  leader (600 on a medium map, +1000 on a special region: REVERSING "How Hegemony is gained"; archives: a leader's `vheg` h (any faction) fell 550-3400
  between two rows (60 g apart) in 18 of 28 archives, e.g. 024424 Atreides 31668 -> 28273 across two Liberate successes on its villages;
  132825 had no capture, h 0 -> 30265 without one drop), a one-time cut worth ~15 days of its spice tax (1000 / 25 days), and an Annex adds the same to us; a neutral Annex adds only
  ours. Pillage leaves the village owned (Devastated, -50% production: `Pillaged`), so it is not credited as a cut (unverified: no
  `vheg` drop was found after a Pillage). The cut is a level, not a rate: the leader's accrual (taxes, craft workshops) is unchanged.
  Capture contest reaches the ranking (killplan 20261218-000633, Atreides won by Hegemony g3698, five captures Sha-dud g1835 /
  Marnit g2761 / Damwahad g2985 / Arn-Al'nit g3256 / Zay-dak g3693, no member order on any of them; `raid` skip why `race` 12-32 rows
  each on four of them): cf4f37e's ranking sat after 2d945da's race skip, so a forecast capture a member could not call a "step" never
  reached it (an ordering fault, not a flip-flop: both were built for the same denial). Built (`rules/capcontest.py`, raid.py): the leader's
  counted forecast captures (`vhu` uid, `vhs` 1 / 3) are never a race skip; every other neutral village is a skip why `rcamp` while the
  member's campaign is live and past attrition (`pressready._camp_live`: level 2, run within `BK_LIVE_T`, phase 1-3). Evidence: Smugglers'
  four neutral Pillages g2500 (phase 1, 3 armies) / g2990 (12) / g3080 (2) / g3120 (5, phase 2) against the base push, 2 of 4 Cancel,
  `kabort` g3095; a Pillage of a village that is no capture of the leader denies nothing (it stays neutral, no Devastation matter to
  the leader), and a step the push will use is a foothold (`foot` hold, annexed). Attrition (phase 0) keeps the step test. `_camp_holds` now
  also holds the campaign's admitted armies for a neutral village (it held them for the leader's villages only), so a contest Pillage
  takes only an army the arrival gate refuses or a spare one (`bcsa` / `bcrl` stamps): never an army the base push counts. The base is
  not preempted: the spare quota and the gate are unchanged, and the go is never capped.
  Why the press / `ready` stayed empty (same match, rows): `raid` `refuse ready` showed H / C / Mi / M 0 because those fields are zeroed
  before the test that fails (the weak test never ran); the failing gate is `_launch_ready`. `bkpress` over 96 rows: armies in reach `ar`
  2980 / 1257 / 1946 (Fremen / Smugglers / Harkonnen), `ah` (campaign-held) 2302 / 923 / 979, `as` (supply only) 89 / 111 / 484, `ay` (ready)
  67 / 0 / 0; Fremen's `wr` 0 everywhere, `soft` 12 of 257 village scans. So the press never ran because the campaign (phase 1 muster,
  `Pm` 450k of `D` 1.2M, `kp` 1, for ~2800 g with one go) held 50-77% of the armies in reach and the rest failed the supply budget or
  the forecast (g1600 Fremen: `bq` 215k against `bh` 744k, the leader's stack at home: correct refusals). That hold is the user's rule
  (the base push outranks the leader's villages) and the spare quota is the lever; the muster that sits far under its bar for 2800 g
  is the campaign's design (bkcamp), not the press's. `raid` `refuse` rows now carry `ns` / `nh` (LOG-CONTRACT) so this is read per village.
  Annex launch reach (choamcouncil 011037): Harkonnen's 12 idle armies g1391-1589 failed `NotEnoughArmies`: the Annex picks (Qadram, Hal-Al'fir, Alifiel 557-667 from the army stack, Ashesek 264) were out of every army's supply reach; rules/join.py `trippick` drops such armies (real `pick` `cand` 0) while the pick simulation takes all armies unfiltered (`cand` 11, `sel` 3-6). Gdak (154 away) was in reach and `sel` 0 in both (the militia's strength; it launched at g1589 with `sel` 4). annex/scoring.py now drops Annex / Pillage candidates no army reaches after such a failed launch (`areach`) so the gauge goes on to a reachable one; `nlarm` names the army states. Smugglers' -35 Authority at g2205 / g2396 / g2603 were Underworld HQ installs (5 + 5 per existing HQ, cdb InstallUWHeadquarter; the `uhqx` row at g2205): the reserve's loose branch (Authority + UHQ_NEAR_AU < cheapest Annex) let each take about 200 s of income with the Annex 124-181 short; UHQ_NEAR_AU 60 -> 180. Annexation gauge (engine increaseGauges): gain per day = factor x valueCache[1122] x Authority production / average Authority cost of the top-3 scored candidates, so a cheap candidate (Atreides' Zay-dak, cost 18) waits for the gauge like a dear one; row `agap` shows the dead time. Hook for annex/focus.py: lift the Annexation gauge when the cheapest ranked candidate is paid.
  Leader capture contest (killplan 194621, built unrun): the leader's neutral captures (hegfinish.py `vhu1`-`vhu3`, verdict `vhs` 1 / 3)
  are Annex candidates of a member with a level >= 1 plan: score x `DEN_CAP_W` 1.5 (guess; annex/scoring.py, before the foothold
  boost and the denial drop, so a dear candidate still drops while the foothold is bound by Authority). Engine / data: the leader's
  jumps there were +1800 per special-region Annex (Za-iel neutral g2324, Qafwan taken from Fremen g2996), +1000 per `ImperialTaxPaid`
  (g1500 / 2250 / 3001), +300 `QuestsCompleted`; no Landsraad resolution touches the tax or what a payment gives (data scan: only
  `TerritoryContest` +500 per special region at the next council and `PortfolioScrutiny` 3 per sold share feed Hegemony, both symmetric
  and never on that match's ballots). Check live: `acand` / `ascore` on a village in the leader's `vheg` c1-c3, a member Annex on it
  before the leader's (`vheg` h of the leader without that +1800).
  Neutral Pillage vs a paid Annex (killplan 20261218-003120, scenario choamcouncil, ~25k Hegemony from g1376, the game ends at 30k): Harkonnen banked 225-372
  Authority g1440-2074 (Annex c 141-304) and Pillaged neutral Qadlulah (g1490-1575) / Qadwaz (g1650-1731) with 5-6 armies while its Annex picks (Tuoin,
  Qadram, Ey-ron: `pick` sim true, sel 2-6) ended `nolaunch` NoAvailableArmy / NotEnoughArmies. A neutral Pillage gives loot and a refill, and denies the
  leader nothing unless the village is one of its forecast captures (it stays owned by nobody and is Devastated 20 days). Built (`rules/capcontest.py`
  `annex_afford`, raid.py, unrun): while one of the faction's Annex choices (the top RAID_KEEP) is a neutral village whose cost the Authority stock pays, a
  neutral village is a raid skip why `annex` (the leader's forecast captures, the Instill Fear target and every enemy village stay candidates; base
  attack paths are untouched); the `raid` start row carries `aa` (1: an Annex choice was paid). Not built, no evidence in the rows: the later stretch g1731-2074
  had no Military siege order at all (the stack sat in Resupply / Patrol / Defense / ArmyFight), so the idle query (life / supply >= 0.9, no order of
  priority >= 3) was empty for another reason; row `nlarm` (units per order kind at each orderless launch) reads it next match.
  Read in choamcouncil 20261218-011037 (Fremen g1220-1570, Atreides g1940-2050, g2190): the idle query's busy closure (`AIUnits.getUnits`, f41297) counts an
  army busy whatever the order priority when its order is in Action (phase 5) at a structure under siege, and only otherwise compares the order priority with the
  query's (Annex 3): a walking prio-1 raid gives its armies to an Annex, an occupying one never does. Fremen's Liberate of Ulval held 11 armies (`nlarm` ms 11)
  for 350 s with 12 `nolaunch` (au 149-295 against costs 116-147). Built (unrun): raid.py abort why `annex` (`rord` raids in Action while `anea` is fresh and the
  streak within RAID_ANNEX_MAX: split, one army finishes; the `vtgt` leader's villages exempt, the denial play stays); the launch skip why `annex` now covers
  enemy villages (not the `vtgt` leader's), and `annex_afford` reads every scored neutral candidate against stock + RAID_ANNEX_SOON s of production (Fremen
  g2190: Sand-fir Pillage, `aa` 0, Ulval c 87 at au 94-101, Kul 47 short). Annex side: built, see "Annex holds yield" (rules/annex/hold.py). Atreides' Tuo Liberate (g1940-2050, owner Fremen = the leader) is the denial play and stays; its
  Zay-dak focus (cost 0, `acand` s 96-124 the best, `ascore` tgt Zay-dak) shows no Annex attempt at all: the scores were right (vanilla's Birnin sat at vs 6-7), `nlarm` NoAvailableArmy ms 11 from g1973 is the first launch row, so the armies never reached the Annex launch (launch path, not valuation).
- Land for the campaign means ground where the army's faction loses no supply: the staging pick (`bkcamp/__init__.py`)
  and the arrival projection's off-land leg (`_arrive_gate`) both ask `shared._nodrain_zone`, which reads the game's own
  `cacheData.alliedZones` (own zone, team zones, and its UHQ zones only for a faction holding attr 1320, which no trait or
  development grants: no Smugglers UHQ zone is no-drain ground, docs/strategy/Smugglers.md "UHQ supply"; a Peace partner's zone only for a faction
  holding attr 456, Corrino's Imperial Command; a neutral zone never). The one test also decides the foothold pack's gathering point
  (`muster.py`: the point `BC_FF_GATHER_D` from the village on the staging's side is used only where `_nodrain_zone` holds, else the
  pack gathers at the staging structure), the approach point's walk back from the base (`go.py`: the first zone off no-drain ground ends
  it), and `gather.py` (a hold only while `Army.isInHostileZone` is false: the engine's own test; user 2026-12-17 live, Fremen held 12
  armies on neutral ground at Ur-Al'gah for no reason). A zone that is no-drain
  never refills the army either: refill stays at villages. The muster's claim loop (`muster.py`) runs the same refill gate
  against the place it sends the army: our capture village (or the partner foothold it backs), the base only without one.
  Projected to the base, a member whose base walk costs more supply than its armies carry (Harkonnen / Smugglers, killplan
  151125: `skip refill` 308 / 216) claimed no army, so the foothold pack never formed (`footcap` x10 on Zay-dak, no `footgo`).
- Foothold pick: the power test (free muster power >= `BC_FF_K` x (at-war armies within `BC_FF_R` + `BC_FF_MIL`)) runs per
  candidate in the scan, so the best-ranked village failing it passes the turn to the next (killplan 20261217-161849: Fremen's
  pick ended `footx` why 5 for ~850 s with 4-5 affordable candidates while the one nearest to staging, or the step gaining most,
  was tested alone; Harkonnen / Smugglers lost the same way). `footx` `np` / `pb` / `pn` say how many it refused and by how much.
  The first capture is what makes a member's armies count in Pm at all (`gfar`), so a pick that ends without one keeps the
  campaign in attrition.
- Third-party villages as footholds / steps (a village whose owner is at war with us: not ours, not the leader's, never a Peace partner:
  `State.areAtWar`): ranked after every neutral / leader candidate (`BC_THIRD_KEY`), held against our raids (`FOOT_CAND`), `footcap` `tp`.
  It does not fire in killplan 20261217-221611: the coalition truce put Harkonnen at Peace with Fremen and Smugglers (`dstat` g1600-1601),
  whose villages were all that stood within reach; a Peace partner's zone drains like any foreign one (REVERSING "Supply drain vs truce")
  and attacking it is Betrayal, so it stays out.
- The stack's reach (killplan 221611, Harkonnen: 15 armies at Hal-Al'fir 628 from Arrakeen, `footx` why 4 `nc` 0 g1840-4310 with `au` up to
  500, `skip refill` su 88 = the arrival projection, raid `refuse ready` = `aimod_raidsup`). Facts: drain is 50 / day (30 s) = 0.28 per unit
  at ~6 u/s (SUP_U 0.35 with the path margin); `Army_Supply_DrainCombatRatio` is 1 (a fight drains no faster); an army at 0 supply loses up
  to its whole max health a day (`Army_Supply_NoSupplies_MaxHealthDamageRatio` 1); max supply is per faction, not per stack: Harkonnen
  125 -> 250 over the game (`selfsup` `ms`), Fremen 155-340, Smugglers 200-420. So a 628 walk (176-220) leaves a 230-supply army at 0.05-0.2
  of max with no drain stop before the base fight: the refill skip is right for the base, and a bigger stack does not change it. A village
  is different: its occupation range stops the drain (`isInHostileZone` false in `isInOccupationRange`), and Annex / Pillage resupply. So
  for a foothold / step the army only has to arrive with the walk paid plus `BC_VIL_ARR` (30 s of drain + the reserve = 67): the step radius
  is `(max supply - BC_VIL_ARR) / SUP_U` from staging (230 -> 465, 150 -> 237, 300 -> 665), never under `BC_STEP_R` 450 (baseline
  9c4f928, never retuned; it matched max supply ~235, so Tab-lab 468 / Za-iel 462 from Hal-Al'fir fell just outside), and the muster's
  claim loop gates a village target on the same arrival (`mu_vl`: route leg off our land x SUP_U <= supply - BC_VIL_ARR) instead of
  `_arrive_gate`'s BC_DEP_SUP x max, which is the base fight's share. The base keeps `_arrive_gate`. The order is a direct `doAction`
  (ArmySiege), not an `AIOrders` one, so vanilla's 0.7 x supply InsufficientSupply cancel does not apply; raids (vanilla Pillage orders)
  keep `aimod_raidsup` and that cancel by design: the chain, not a longer raid, brings the leader's villages in range. Unbuilt: a Harkonnen-
  type faction (max supply ~230) at 628 still has no one-hop village in some maps: its remedy is the Supply Drop (reach rule in `sdrop`).
- Arrival by life, not by supply share (killplan 20261217-231522, built unrun; overturns the 0.5 / 0.15 supply-share floors of 43b2ab7 and the
  "the refill skip is right for the base" reading above): after the campaign restarted g3510 all four sat in phase 0 for 900 s (Atreides 25.3k ->
  30k, Pm 0.72-0.84M against the bar ~1.0M, P 2.1-2.3M) because Harkonnen (374-430k) and Smugglers (660-940k) were `gfar`: refused for an
  arrival under half their max supply, though an army that walks dry arrives with what is left of its life. `shared._arrive_gate` (the one
  test of Pm's `gfar` / `sh`, M, the muster claim, the dispatch and the march admission) now projects supply on arrival = supply - `SUP_U` x
  the leg off our land, less the ring fight (`BC_ARR_FIGHT_S` 30 s of drain, none under a Supply Drop); the shortfall is walked at 0 supply
  (50 supply = 1 day = the whole max health: `DRY_DEATH_D`) and the army must keep `BC_DEP_LIFE` life at the end (`BC_ARR_LIFE_DMG` 0.4 on
  a damaged main base). A foothold is a supply aid only: it shortens the leg (`ndland`), it is never what lets a member count in Pm.
  Foothold members and the go (`go.py`): a member whose foothold capture runs holds out of the go at most to the stack's departure
  (`GO_DUE` less its walk), and the due includes the pack's remaining `BC_FF_GO_T` (`kdm`), so the stacks still arrive together.
  One test decides count, send and pull: the go's marcher test, the raze's wave test and the membership sweep (`starved`) call
  `_arrive_gate(march=True)` (current supply and life, the rest of the walk, the ring fight) instead of the `DR_HOLD_SUP` share; `_foot_reach`
  reads the same dry allowance. Other readers of the old floors, not in bkcamp and left as they are: `heal/picks.py` (`bc_go`, `dk_hold`) and
  `heal/retreat.py` (starving owners) read `DR_HOLD_SUP` for the heal / retreat decision, `free` (behave `build_free`) reads `BC_DEP_SUP` of the
  current supply at departure (an army leaves home resupplied). Archive 231522 limit: Harkonnen's `pmx` g3510 `gfar` 342605 `pmo` 0, stack at
  x 1288 (`selfsup` ms 160) ~770 from Arrakeen; Smugglers g3805-4300 `gfar` 664-967k `pmo` 0, ms 200 at ~856 (g3555-3740 it was not gfar: `pmo`
  420-582k). Their walks cost 180-254 supply (0.28-0.35 per unit) against 160 / 200 plus the fight: ~1-2 days dry, so the life gate refuses
  them too: only Atreides-near stacks and moderate shortfalls (<= ~20 supply) are admitted; the far members still need a foothold or a drop.
  Heal / retreat follow the same projection through the march record: `heal/picks.py` (`bc_go`, `dk_hold`) and `heal/retreat.py` (the short
  loop; `mission` already honored it) skip the `DR_HOLD_SUP` share for a protected marcher (`bks.march_member`), whose sweep releases it when
  `_arrive_gate(march=True)` says it can no longer arrive with the life; non-marchers keep the share floor (those modules are built before
  `rlen` / `ndland` exist, so they read the record, not the projection). Persistent foothold cost: `muster.py` posts `bks.FOOT_COST` (`bcfco`,
  no freshness) at every pass that priced a real cost (the running capture's, the cheapest candidate's, a waited-for one's), and
  `annex/scoring.py`'s race reading takes it as the need instead of `RACE_REF` (kept only until the first pricing).
  Foothold rows 231522 (Harkonnen `footx`): why 5 g2650 pb 289092 vs pn 291000 (au 355, cost 302) refused by 0.7%; Birnin capture g2640-2795
  (au 420 -> 102 by g3395); why 4 g3530 au 131 vs cm 309, sv 28 days, `den` 0 (the leader's finish under what saving fits); `pn` = BC_FF_K x
  (hostile armies within BC_FF_R 250 of the village, incl. those heading there, + 150k militia): the force at the candidate (Smugglers g3800-3970
  pn 0.79-1.5M = Atreides' ~0.5-0.9M home army near it) against our free `pb` (75-722k with `nf` 3-14 of 15 armies not free). Not changed:
  the bar is on location, the shortfall is power. Supply Drop: bought (`opbuy` Harkonnen 22, Smugglers 3), cast (Harkonnen 1) and credited in the
  gate (no fight drain, ring at BC_DROP_IN); it shortens the dry leg by ~75 supply but does not make a 700-unit walk affordable.
  Check: `pmx` `gfar` falls for Harkonnen / Smugglers and `pmo` > 0, phase 0 -> 1 before the leader's last 5k, `approach` rows for all
  members with `left` near 0 at the `kstrike`, no `onring` stack far under its life; `skip refill` su / hp% of the walkers, a
  stack that arrives under ~40% life (the guess `BC_ARR_FIGHT_S` is too short or SUP_U too low).
- Waiting for an untargetable candidate (`footx` `up` = such candidates, `ul` = seconds left of the cheapest one): the village traits with attribute
  Untargetable are `Devastated`, `FreedforAll` / `Freed` (Just Freed, 20 days after a Liberate), `Taxed`, `NukeDevastated`, `Abandonned`, `RenegadeControl`
  (data `trait`; Ecaz Sanctuary is a permanent village trait). The engine tells temporary from permanent: `ent.Object.get_traits` ->
  `TraitsManager.applications` (`logic.Application` id, style) and `TraitsManager.getAppEndTime(app)` = startTime + duration, null when
  the application is not temporary (REVERSING "Zone trait applications"). `muster._untarget_left` reads the longest end among those ids on
  the `ub` candidate; none (permanent, or an id it does not list) reads -1 and the village is never waited for. With no tested candidate
  (`nc` 0) and one pending, the pick posts the denial reading for its Annex cost when its block ends within `DEN_SAVE_FRAC` of the days to
  the leader's finish (a day is 30 s). Killplan 221611: Harkonnen at the 500 cap g2415-2685 while Tuo-Al'mah was Just Freed (g2130-2730),
  a Qadlulah Annex (g2649, 1227 from the base) charged -215. Marnit (203635) was not traced to its trait: whichever it was, a permanent one
  reads -1.
- Foothold candidates are held against raids: a neutral village the scan counted as a candidate (past owner / siege /
  Devastated, before the Annex cost test) is stamped (`bcffc`, `FOOT_CAND`) and `raid.py` skips it for `FOOT_HOLD` 30 s
  (`raid skip` why `foot`). Killplan 190306: Smugglers' own `raid start` on Run-riyah (Pillage as the siege action) was
  joined by both `footgo`s, so the occupation had an action already and no `footann` ran; Fremen pillaged Za-iel (g1456) and
  Harkonnen Zay-dak (g1178, g1913); Devastated 20 days (~630 s) = no candidate (`footx` why 4 `nc` 0) g1445-2150. A leader's
  village stays raidable (the press); a candidate already Devastated leaves the scan as before.
- A go member none of whose campaign armies (`garr`) can reach the base (all `gfar`: `_arrive_gate(full=True)`, the `pmx` test)
  runs the muster's part (`mu_start`: its foothold capture, else staging) instead of idling, `bcamp` act `gofoot` (`n` = armies, once
  per 30 s). Killplan 190306: Smugglers all `gfar` g2205-2680, no `footcap` until the go ended. One reachable army keeps the member
  in the go as before (the base attack has first call); a capture that brings the base into reach returns its armies to the go.
- `muster.py` stages on friendly land and can seek a foothold. In `go.py` the ring can commit
  against D, against the strongest fresh M, or against both Da and a share of M. The ring
  counts only ready attackers: armies on the ring point that pass `shared._ready_gate` (no
  order, alive, refilled, not on a strike or worm hold, no claim above P_RAZE). That one gate
  also decides the march to the point and the wave's dispatch in `raze.py`, so the power the
  commit reads is the power that is sent. Support near the base (fighting armies, `sup`) and
  armies still arriving (`arr`) are logged apart. From `BC_KS_DECIDE_T` s on the arrival
  plateau decides: ring plus arriving power (`bcsap` peak, `bcsat` last growth of
  `BC_KS_GROW` x the floor) unchanged for `BC_KS_PLATEAU` s with the ring at the floor
  (`BC_KS_TO_K` x the Da bar; the floor of every fallback commit, not the mass bar) commits (`kstrike why plateau`); under the floor it logs
  `kabort`, sets `bcsgu` and the phase regroups at once (reinforce at the muster, restage
  in a new go); growth keeps waiting. `BC_KS_GATHER_MAX` stays the one fixed max (armies idle
  in enemy land drain supply, and the go cap must leave the wave time to fight). The refill gate of M, the muster and the ring march (`shared._arrive_gate`)
  projects the supply an army arrives with: supply - `SUP_U` x the leg walked off our land to the ring (100 from the base; an
  army on our land walks only from its edge, the base's `aimod_land` distance less the ring; one more than `BC_STAGE_AT` off our
  land walks the whole distance). It needs `BC_DEP_SUP` of its max on arrival to be dispatched or counted, but only
  `DR_HOLD_SUP` once on the march: a dispatched army belongs to the wave and `refill` pulls it only when it can no longer
  arrive above the starving floor (life under `BC_DEP_LIFE` still pulls it). A Supply Drop credited to the campaign
  (`shared._drop_credit`: `sdrop` holds a ready one reserved for the live campaign, map `sdcamp` seen within `SD_FRESH`, a complete unused
  one at all, map `sdhd` (the reservation starts only in phase 1 / 2 and phase 1 needs Pm: without this credit the entry projection
  never reached a base 450 off our land and no drop was ever reserved, killplan 120610), or our drop
  already runs on the base's zone, `sdz`) ends the projection `BC_DROP_IN` (60) from the base, inside the zone where the drop
  refills 80 / day and stops the drain, and lets an army arrive down to `DR_HOLD_SUP`; the drop is cast on the base's zone once
  `BC_SD_N` armies off our land stand within `BC_SD_R` of the base, at any supply (the zone effect lasts 90 s: it serves the
  strike and its step-in, not the walk). A plain 0.5 share would let armies leave just above it and
  fall under it crossing enemy land. A staging whose walk off our land costs more than the army's supply (Smugglers 600+, max supply 155-200)
  never counts. The early commit (`bar`) needs the ring at BC_KS_RING_M x the strongest M or more; the plateau, decide-time and timeout commits need only the floor (`kneed`): since c4e8166 / 1ecb7bb the mass bar was also their floor and killplan 165117 ended all six rings in `kabort` (356k / 429k / 165k / 0 / 0 / 0 against floors of 0.7-1.0M, zero strikes in 2100 s, base 100 -> 88). No faction kills the base on the first try; a strike that takes part of its life and retreats is progress (125641: ring 307k took 100 -> 85, a 165k wave 85 -> 66), so only a ring under the defenders' power (the floor) restages. `ks_mt` (`kstrike why melt`, map `bcsrp` = the ring's peak this go, `BC_KS_MELT`): a ring that holds the Da bar, is under the mass bar and has shrunk by that share from its peak commits at once, because armies waiting on the ring are fought where they stand without a wave (165117: ring 872k at g2230, the defender's 520-740k on it from g2234, 356k at g2305); M itself counts a claimed army in the go only while no foreign order holds it (Patrol is not one, as for `aimod_free`) and, when it stands beyond BC_MUSTER_R, only if it passes the arrival gate (killplan 122247: strikes of 183k and 18-36k against 1.14M with M 845k, Harkonnen 82 `skip busy` at its staging, Smugglers' armies 800 out `skip busy` / `refill`). The clocks (`BC_KS_DECIDE_T`, the plateau read, `BC_KS_GATHER_MAX`) count from the stack's planned arrival `kdue` (map `bcgdu`: the go
  time + the longest member walk; negative while the stacks still march, so a march is never a wait nor a `kabort`), not from a dispatch (see
  "March" below). The ring, arriving power and floor are already sums over every member
  of the base, so a `kabort` (`bcsgu`) is the whole base's ring under the floor, never one member's; the go cap in phase.py bounds
  the wait. It commits
  a ring at the floor, else aborts. A member not at war with the target (peace, grace after
  its forced peace) is no member: its pass logs `nowar` and ends, its armies leave P / M and
  the ring. While the base's regen / +10 armor window runs (`resregen` > 0 on `bcp`; REVERSING
  "Base death") no go starts and no strike commits (`kwindow`; the go's cap ends a deferred wait). Each army the gate or the claim
  refuses logs `bcamp skip` (why busy / dying / refill / hold / worm / claim / starved /
  route); each wave logs `wave` (base life `hp%`, `since` the previous wave, `nw` surviving
  wave armies); `direct` carries `age`, the time since the wave left. Inspect `kring`,
  `gather`, `kstrike` reason, ring strength and participating members before relaxing the bar.
  March (user 2026-12-17: gathering and waiting on enemy land is inefficient; players move one big stack and plow through, annexing villages on the way or
  pushing the base; killplan 194621: three goes, no strike; armies waited at a rendezvous 250 out on Atreides land and at a ring ~100 out, bled ~0.5 %
  of max supply a second, were pulled home by `refill` / vanilla Resupply and engaged at 190-340 out, ring 535k -> 42k in 20 s). Each member forms its
  stack on its own no-drain ground (the muster's staging) and the stack leaves as one and keeps marching to the ring point (`kring`), 100 from the base on
  the safe bearing: there is no rendezvous and no wait on enemy land. The members are coordinated by departure time, not by a point: every member whose
  armies can walk to the base posts the walk of its stack (map `bcget`, `walk` on the `approach` row: the farthest of its `garr` armies passing
  `_arrive_gate(full=True)`, to the ring, at `CONTEST_SPD`, frozen at its departure); the go's planned arrival is `kdue` = go time + the longest posted walk
  (map `bcgdu`, fixed at the first pass that has a walk: a member that becomes reachable later joins late, the wave's `_late_member_wave` path); a member
  keeps its claimed armies at staging until `kdue` less its own walk (`gdep`), so a shorter walk leaves later and the stacks reach the ring together;
  `bcapt` stamps the departure and releases late armies at once. Rows: `approach` (`n` armies sent, `walk` s, `left` s to the planned arrival, `wait` s
  held after the go time), `onring` (a stack's ready power `p` on the ring, `since` its departure), `gather` / `nogo` carry `due`. `nogo` also carries `low` (armies not on the ring yet: a stack waiting for or walking from its departure is normal), `lsup` (the part of `low` that failed the supply share) and `dep` (s to this member's departure, negative: a late member). A non-member army is not sent once it would reach the ring more than `BC_KS_DECIDE_T` s after `kdue` and the strike is not committed (`skip` why `late`; killplan 20261218-005819: eight stragglers re-admitted after `kdue` with `left` -4 to -61 walked one at a time into the defenders and were released at the abort, and Harkonnen's go-6 late stack, `wait` -57, `walk` 109, left its armies to a neutral Annex); the armies stay free for vanilla's picks, never claimed, never taken. `take` rows carry `ph`, the taken order's phase. The walk speed
  is each army's own `Unit.getSpeed` (null ref, clamped to `BC_KS_SPD_MIN`..`BC_KS_SPD_MAX` x CONTEST_SPD = 0.5-2 x 6 u/s; a reading under the clamp reads CONTEST_SPD): the
  stack's `walk` is the longest of its armies' (route length to the ring less `BC_KS_RING`) / speed. Under a flat CONTEST_SPD the Fremen stack (killplan 20261217-221611,
  `due` 3673) stood on the ring from g3650 while Smugglers' first armies came at g3695, and bled to the defenders alone (hp 100 -> 4-24 % before any `kstrike`): check `walk`
  against `onring` `since` (a faster army idles at the door, a slower one arrives after `kdue`).
  Ring distance (`BC_ARR_RING` = `BC_KS_RING` 130, was 100): gun range 80 + the on-point tolerance `BC_KS_AT` 45 + 5. An army within 45 of the ring point is on the
  ring and stays, so with the point at 100 the stack stood 55-100 from the base; the same log has 26 `in80` rows before the strike, every one at d 55-79. The ring bearing's
  turret-village distance `BC_KS_SAFE` is 125 for the same reason. Cost: the stack's step-in is 30 longer (about 5 s); no gate.
  Finisher: the strike floor (`kneed`, the plateau / decide-time / timeout commits and `kabort`) and the muster's near-power bar (`BC_GO_NEAR`, muster -> go and the in-place re-arm) scale with
  sqrt(base life ratio) like the mass bar (`kmk`) and the phase bars (`bsc`), so a base at 4 % is finished by what reaches it (floor 0.2 x the Da floor; 1593 hp = ~4 armies by 9 x sqrt(1593 / 9535)). The floor
  of 206-247k at hp 3-4 (`kabort` Fremen g4110 ring 103k need 247k) did not move with the life. Not changed: `VP_CLOSE` only keeps the target (the leader stayed the same, so `mode close` is not what decides a strike). The commit tests are unchanged except for the
  wait: the stack due on the ring (`q` = now - `kdue` >= 0) with the ring at the floor and nothing arriving commits at once (`kstrike` `why arrive`);
  the mass bars, `melt`, `plateau` and `timeout` stand; the ring under the floor `BC_KS_DECIDE_T` after the arrival ends the go (`kabort`). The go's
  time caps in phase.py (`BC_GO_MAX` / `BC_GO_CAP`) count from `kdue` too. Where the walk would starve the stack (`gfar`: its armies cannot reach the
  base even at max supply) it advances by extending its own ground instead: the muster's foothold / stepping-stone Annex (`gofoot`, `footcap` /
  `footgo` / `footann`: each captured village is no-drain ground, the next pick is taken from it, `_foot_reach`), and its armies join as a late
  member when the base is in reach. Removed with this design (each was the answer to a wait on enemy land): the rendezvous at 250 / on own ground to
  450 (89af93c, c2c2752: no wait, no point; the 194621 point had no own ground on its bearing), `krdv` and its `bcsrd` release, the `drain` / `pack`
  commits and `_arrive_gate`'s `reserve` (f033980), the `ksp` on-ring dispatch clock (66fd0ba) and the dispatch-based clocks of 4300bd4 (clocks and
  go caps now count from the planned arrival). The base-kill Supply Drop (`sdrop.py` `BC_SD_R` 250, 3 armies) no longer waits for a release: the
  stack is inside 250 only for the last ~25 s of the march and strikes on the ring, within the drop's 90 s. Not built: a stance that stops an
  idle ring army from answering an attacker (the Attack site stays vanilla's); a hero attacking the ring (Fremen vs hero, 190306 g2290) is
  fought as before.
  Kit timing: Defense Breaches / Sabotage (`opsbrain/casting.py` `_bk_wave_arrival`, `BC_BREACH_R` 250) need a wave stamp (`bcdpa`), which only the
  direct raze sets after the strike commit, so the stack on its march does not fire them.
- `raze.py` sends waves at the base. Check `direct`, `in80`, `bcp`, operation timing and
  reinforcements. The wave retreat hold and rotation can change which armies stay exposed.
  Wave chase (killplan 190306, Smugglers g2980-3020): a base takes damage only from armies whose fight state targets it
  (ArmySiege; REVERSING "ArmySiege ends": one target per fight). Atreides' defense there was two Hawks (A_Ship, flying, 250 hp,
  range 35) kiting at 70-110 from Arrakeen; vanilla micro's Attack site (`ArmyFight` on the nearest army) turned the wave's armies
  from the base (d31) after them to 60-130 out, and `direct` left a fighting army within BK_BAL_R alone ("micro has it"): hp 99 -> 86,
  Resupply `busy`. Now a wave member of this go (`bcdpa` >= go time, claimed, DR_WAVE_T) is refused the ArmyFight on an army
  farther than BK_ENGAGE_R (70 = siege stand-off 31 + Hawk range 35) from the base (micro.py `wave_chase`, log `wchase`), and a
  wave member fighting beyond it is counted not fighting: `raze.py` re-sends ArmySiege at the idle cadence (`dchase`). A defender
  that engages the siege at the base (inside 70) is still fought. The ring's armies and walkers outside a wave stay vanilla's (a
  hero attacking the Fremen ring, g2290, is not covered: see March). Check: `wchase` rows, `direct` `nf` / `n` while the
  wave stands, `micro` Attack(ent.Army) on targets > 70 from the base for wave armies = none, base hp per wave.
  In `phase._emit_trade`, `kitend.lost` measures the fall from peak wave presence in the
  campaign area. A withdrawal can look like a death. Compare actual losses, damage retained
  after healing and time left before victory. Log zero-damage attempts separately. The trade
  ends a go only after the wave is gone from the area: `kitend` then re-arms the go in place (phase 2 -> 2) when a member holds
  Defense Breaches or the leader's finish is urgent, else regroups (the kit is spent; the muster
  waits for the next one). Re-arm drops the strike markers, the ring and the arrival plateau, sets
  a new go time, and the survivors and reinforcements regather; a ring under the floor ends it in
  `kabort`. No war, a plan level under 2 and the regen window are the entry checks that stop it.
  `kitend.dhp` is the base's share taken since the strike.
  A spent strike re-arms the go (`phase._emit_spent`, log `kspent` age / hp): a committed strike whose base life has not dropped
  by BC_KS_DROP for BC_KS_STALL s (maps `bcsdh` / `bcsdt`) ends in place like a re-arm (phase 2 -> 2, new go time: the wave stamps are
  old, so survivors, the healed and the late members regather at the ring and the next strike commits on the ring's own bar; a ring
  under the floor is `kabort`). Damage is permanent (no regen outside the Landsraad window), so it is built on, not restarted from
  the muster, but a re-arm (this one and the `kitend` one) starts a go only where a go from the muster would: `p_rearm` reads max(M, Pm) >= the go bar
  and M >= `BC_GO_NEAR` x Da; short of either the campaign musters (phase 2 -> 1, no regroup wait: nothing failed) and the muster's own go test, hold and exit bar decide.
  Killplan 203635: the re-armed go 3 (g2450) had M 153k against a ring floor of 177k (15 wave armies dead or healing, Pm 438k), marched 1-2 healed armies
  alone (`approach` n 2 / 1 / 1, `onring` 17k), `kabort` g2585, then 120 s regroup; the next go came g2835 on the 1.5 / 1.65 bars. The time caps of the go no longer decide a go that is still striking. Killplan 125641 (Atreides leads): one strike
  (g3420, ring 307k of D 1.2M), base 100 -> 85 by g3570 (the wave's armies rotated out at 25% life and healed 300 off), 66 by g3920 (a
  second 165k wave), then only single armies walked in (the wave stamp sent each healed army straight at the base, where
  Atreides' field armies and `hunt` killed or turned it) and held the go to g4225 with M 1.0-1.27M and the marker of the first strike
  blocking any second ring. `skip busy` there is real orders, not a leak: Harkonnen's vanilla Annex siege of village 1141 (prio 3,
  4 armies), Fremen armies on heal / Resupply trips, Smugglers armies in worm escapes and a village fight at their staging.
  The strike's mass bars read the base's remaining life: damage ~ N^2 (REVERSING "Base-kill arithmetic"), so the armies a kill needs
  scale with sqrt(life ratio) and the early commit's ring holds BC_KS_RING_M x sqrt(life) x M (`go.py` `kmk`; the Da floors and the muster bars
  compare with the defenders, which a damaged base does not change, so they stay). An army on an accepted micro Flee Move to a point
  it hasn't reached (`micro.flee_owned`) is `hold` in `_ready_gate`: not counted, not sent, until it arrives (one owner: before, the
  campaign re-sent a healed army at the base every 5-10 g while micro fled it back).

- Mass at the base (killplan 134810 / 125641; `bcp` `n80` peak 8, the coalition's n80 >= 5 for 170 of 1025 s, >= 7 for 60 s). Per strike
  (positions from the rows' army records at commit + 20 s): Fremen 7 / 6 / 3 / 8 inside 80, 3-4 within 300, 1-2 beyond; Harkonnen and
  Smugglers none within 300 (Smugglers 15-20 armies 700-800 out: `skip refill`, the supply walk; Harkonnen 5-13 out, at peace
  with Atreides until g3320, then 1-3 free armies of 13, the rest in vanilla Annex sieges, prio 3). Only the Fremen strike
  (16-18 armies, 7-8 healthy at the ring); a wave decays 7 -> 1 in ~90 s (6 rotation exits at 25-39% life), the next one
  stands 150-185 s later. `skip busy` (Fremen 126 rows): 78 within 60-200 s of a `rot` exit / back (the vanilla Resupply or heal trip
  that holds a healing army: legitimate), the rest ArmyFight / ArmySiege orders at the base and raids; Harkonnen's are its Annex
  sieges (57 of 59 rows with an order record), Smugglers' Annex / Pillage / Liberate at its staging. The 45 ring radius leaves 0-3
  fringe armies out per strike (47-72 from the ring point, at the gun edge, counted in `arr`): not the limit. Fixes: a rotation
  release clears the army's wave stamp (`rotate.py`: it re-enters through the ring, refill gate and pack bar, not singly straight
  at the base; the old stamp let a cap-released army at 25-70% life walk in above LIFE_CRIT alone); a member that has not launched
  `BC_WAVE_JOIN` s after the commit is a late member (`shared._late_member_wave`, called at `go_dr`): its armies wait for the second
  wave's pack bar (BC_WAVE2_K x the ring + arrival peak) instead of leaving one by one (Harkonnen `wave` K 26k / 26k / 58k).
  Rotation walks only to a SAFE structure (`rotate.py`, strand._nearest_home strict: aimod_unsafe level 0; a contested one is no
  home, not merely a detour farther): killplan 203635 lost 11 of ~15 dead rotated armies at the Arslulah sietch (contested; an Atreides
  MissileBattery and militia beside it, our trickling armies inflating its `own`), held there by the rotation's emergency hold. No safe
  structure: no rotation, the army stays with the retreat / micro logic; a rotation whose way turns unsafe is released (`rot back` why `nohome`).
  Busy Annex sieges (settled): Harkonnen's 57 + 41 busy rows (134810 / 125641) were all Annex sieges of neutral villages (Hal-Al'fir 628,
  Sand-fir 665, Qadwaz 578, Hultah 807 from Arrakeen; 3 Pillage), none of the leader's, by armies at 310-550 supply that pass the arrival
  gate. The dispatch (`_ready_gate` with the refill gate on and no worm label: ring march, first-wave dispatch) now takes such an army
  out of its Military order (priority under BC_PRIO, a structure not owned by the base's owner; `_take_army`, the others keep the
  order), after the gate's other tests, row `bcamp take` (`a`, `vil`). A siege of the leader's own village, an order of priority 4+
  and every other order type but the two below stay busy. A Discovery order, and a Resupply order of an army at `BC_TAKE_LIFE` (0.9, vanilla's heal-trip bar; a guess) life or more (a supply trip, not a heal), are taken the same way (`shared._takeable`, M / Pm and the dispatch read it; `bcamp take` `bo` = the order type, no `vil` when the order has no structure target); the refill gate decides afterwards whether the army can arrive. Killplan 20261218-000633: 20 Discovery and ~30 Resupply `skip busy` rows were healthy Fremen / Smugglers armies; most of the other busy rows (Harkonnen's 52 in g2545-3000 included: `bo` 4, not an Annex siege) were armies at 25-60 % supply 540-700 out or healing at 20-90 % life, which stay as they are (`footx` / heal). M / Pm (`numbers.py`) read the same predicate (`shared._takeable`): such an army counts as
  available there, so a member whose power sits in neutral Annex sieges is not held out of the muster / go bars. Exception (killplan
  20261217-203635, the "Fremen attack on Ulval"): a neutral village within `BC_FOOT_NEAR` of the base is a foothold, and its Annex is
  never taken, whoever picked it (the muster's own pick is `bcfan`; vanilla's Annex picks a foothold by the `FOOT_W` weight in
  annex/scoring.py, unrecorded). The go had taken Fremen's 10 armies out of the Tuo-Al'mah Annex (313 from Arrakeen) 104 s in, parked them
  45 s on neutral land (`whold` src resupply, `nogo` `low` 12), and marched them at ~97 supply on a zone route ~2x the straight line
  the arrival gate projects (hop 741,768 is 61 from Ulval, 796,742); the tail ran dry there (`skip refill` su 36 at g2930), idle on
  Atreides land, and vanilla's Resupply sent them to Arslulah (833,713, 47 from Ulval) past its militia: no Ulval order existed (the
  g2933 `sfc` Liberate row ended in `space` why fc). Two follow-ups:
  the arrival gate's leg is the zone route's length (`aimod_rlen`, travel.py: the hop centres of `aimod_route` taken again from every hop, ended
  where a hop lies within `BC_ARR_RING + BC_KS_AT` of the base, as go.py's `gz_dir` does), not the straight line, for every base-kill caller
  (`_ready_gate`, the go's `gfar` test and walk `gmd`, numbers.py M / Pm / `pmx`, the muster's foothold gate; the village presses in pressready /
  strat keep the straight line: vanilla orders those). A stack whose route starves it is refused at the departure hold (`gdep`) and, once even
  max supply cannot reach (`gfar`), advances by the foothold chain (`gofoot`) instead; and the heal / resupply judge (`aimod_unsafe`) reads a walk
  that passes an at-war faction's village with >= `RALLY_MIN_H` power within `LOCAL` of it (militia, turrets, armies) as overwhelming, as it already
  did for our own sieged villages: vanilla's Resupply picks the structure with the smallest squared-distance key and our wrapper (`safe_heal`) adds
  `DETOUR`^2 / `PENALTY`, so the Ulval gauntlet to Arslulah (307 away) now loses to Arn-Al'nit (411 away, clear line).
  Entry reach (killplan 20261217-151125, `shared._leader_press`): in phase 0-1 Pm counts an army held by a Military siege of the
  leader's own village (still never taken by the dispatch, never in M). Pm had excluded Fremen's 12 armies (692-807k) in Annex /
  Liberate sieges of Atreides villages for g3330-4155 while Pm read 57-570k against an entry bar of ~1.0M; phase 0 kept pressing
  and the base took no damage for ~1400 s. The press yields once the campaign leaves attrition (`strat drop why camp`).
  The first wave is unchanged, so a solo strike by one member stays possible. Live rows: `bcp` `n300`, `skip` `bo` (the AIOrderType
  of the order behind a busy: 1 Military, 2 Defense, 4 Resupply, 5 Discovery), `wave` `K` / `nw` / `since`, `rot` `in`.

- Member at peace with the target (forced peace after a Diplomatic Congress, PeaceGracePeriod; `bcamp` act `nowar`: `n` armies held,
  `s` the staging): its pass no longer ends at once. `bkcamp/__init__.py` `_emit_npstage` keeps the armies that stand at its staging
  (within `BC_STAGE_AT`, or already ours with a live claim) claimed there, below the refill floors / striking / worm held ones
  excepted; no numbers, phase, bind or go. `pairs.py` re-declares when the grace ends
  (killplan 134810: Harkonnen `blocked` r 28 at g3010, `dwar` at g3320, within one day of the window's end), so the armies are
  at the staging when the war returns. Release (user: "cease fire should stop ... do some stuff while ceasfire holds"; killplan
  20261218-005819: Smugglers' 9 armies stood at staging g3130-3440 on `nowar` n 5-9 while the leader went 27k -> 28k; evidence that
  overturns fd5a8e9's "holds its staged armies", whose cost the first live peace made visible): while the peace's time left (the engine's
  PeaceGracePeriod on the pair, `getRemainingPeaceOfferingGracePeriod` x DAY, read rounded down) exceeds `BC_NP_BACK` the pass does not
  hold: claims are not renewed (lapse in CLAIM_TTL), a protected marcher's membership ends (`bcmem` release why peace), the campaign
  stamp is dropped (`bcamp` act `nrel`: `n` released this pass, `na` armies, `left` s), and Annex picks, neutral captures and strat use
  the armies. Within `BC_NP_BACK` (or no reading) the hold above returns and a free army outside `BC_STAGE_AT` walks to the staging
  (plain Move every `BC_MOVE_T`; one with an order of its own finishes it). A war that returns finds them admitted by the muster as
  before. Unverified live: that nothing else (strat's plan-level-2 reads) keeps a released army idle, and the return in time.
  `pmx` carries `po` / `pmo`, the reporter's own share of `p` / `pm` (those two are the coalition's,
  the same for every reporter, so a member that sends nothing was invisible in them: killplan 134810 Smugglers' `gate` 0.4-1.2M
  is its whole force, refused by the arrival projection: a 700-800 walk off its land costs more supply than its armies carry, and
  dispatch (`skip refill`, d 560-800) refuses the same armies; Pm and dispatch agree). The one remedy is a nearer no-drain ground, and
  that is an owned village: an Annex foothold (`footx` why 4: the Annex cost). A UHQ foothold never was one (Ruled out: Smugglers HQs stood at 107-326 from Arrakeen from game second 920 and the nearest no-drain ground stayed 743-781, because no trait grants attribute 1320, the engine's condition for an HQ zone in `alliedZones`; the lead pay `UHQ_LEAD_PAY` was removed, 3cd5420 / 7485895). Authority is the real limit: 17 HQs took ~680
  (5 x (n+1) each, 40-50 at the 8th-11th) while the foothold's cost stood at 175-230 and income is ~7 a day, and the denial reading
  held back only neutral Annexes. The cap wrapper now also holds an HQ that would leave less than a fresh denial reading's cost
  (`uhqhold`); `footx` carries `cm` (cheapest refused cost), `sv` (days to save it) and `den` (reading posted).
  Chain reading (killplan 20261217-201717, Smugglers / Harkonnen `gfar` all game; Authority income ~0.2 / s = 5-7 a day, so a step of
  cost 163-295 takes ~1000 s): where the Authority went. Harkonnen: one `footann` (Qadwaz 163, g1620), then 39 -> 216 against `cm`
  218 g1670-2610 (income only, no leak), 223-405 unspent g2610-3615 with `footx` why 5 (the one affordable candidate refused on
  `pb` 18-370k free power against `pn` 225k+: the armies were in `Defense` / `Resupply` fights at home). Smugglers: `nv` 7 and no
  Annex completed from g1229; of ~380 spent after it ~270 went into six HQ installs (n 8 -> 14, 5 x (n+1) each, drops 32 / 73 / 44 /
  38 / 41 / 46 between `econ` rows, new `uhqx` hosts at the same seconds) and the Damwahad Annex order (g1869, cancelled g1935 after
  a fight). `au` was over `cm` only in `why` 5 rows: `cm` is the cheapest candidate refused on cost, the affordable one was refused
  on power (`np` 1, `pb` 85-214k against `pn` 225k, g1740-1930 / 2375-2910 / 3125-3625: 1200 of 2400 s). The HQ hold missed the
  instant the Authority reached the cost: the pass found the candidate affordable, the power test refused it (why 5) and the
  denial reading is dropped then (more Authority does not help neutral Annexes), so g1975 two installs (105 of 202) put the stock
  back under the 205 cost. A second reading (maps `bcfnt` / `bcfnd`, `bkstate.chain_need`) is posted whenever the pick found
  candidates and ended on the cost or on the armies (why 4 / 5): the cheapest candidate's cost, same freshness, same DEN_AUTH_CAP /
  DEN_MIN_D bounds; only the HQ cap reads it (hold = the dearer of the two readings); neutral Annex scoring is unchanged (no
  flip: the denial reading's why-5 exit stands). `footx` carries `ca` (cheapest candidate cost, affordable or not), `cp` (chain
  reading posted), `nf` / `rf` (armies the last power test left out: not free / sent to refill). Unbuilt for lack of evidence: the
  step rank (gain only, affordable candidates only; no step was ever reached) and the power bar (`BC_FF_MIL` 150k x `BC_FF_K`).
  Armies side (killplan 20261217-203635, build 4c3f656, Smugglers `footcap` x22 / no `footann`): the pick held Marnit (a step, 366 from
  the staging Damwahad) from g2235 to g3195 and `footsg` read `ba` false (`Entity.canBeAttacked(us)`: untargetable / dead / NoFight)
  in 22 of 22 rows with `n` 0 armies near it, so no siege order could start (it ends at once, REVERSING `ArmySiege ends`) while the
  muster claimed up to 17 armies for the pack (`muster` n 17 -> 1, `claimx` held 65, `ownrel` mission Marnit reassign) and the pick
  alternated with `footx` why 5 as the free power read 245-787k and then 85-214k. 201717 had the same on Harkonnen's Tuo (`vl` 0,
  `ba` false, `n` 0-4 idle, g2730-3310); Fremen / Harkonnen picks that worked read `ba` true. That is the deadlock: the held armies
  waited for a capture that could not start. The candidate scan now drops a village `canBeAttacked(us)` refuses (not one we already
  besiege / occupy) and counts it (`footx` `ub`), so the pick moves to the next candidate. Why Marnit stayed unattackable is not read
  from the rows (the Devastated trait test passed): check `ub` and `footsg` `ba` live. The Supply Drop's `opveto` rows are vanilla's own launch being
  vetoed by design (`ops.py`: vanilla never launches military ops; the drop is cast by `sdrop.py`); casts follow the drops held
  (Fremen 3 in 1000 s, the others' `see` n 0: their armies stay home), and the wave stood at 71-99% supply, so a drop was never
  what limited the siege (it gives supply, not life).

### External capture goal

The supported goal is **capture**. See [goal transport](TESTBED.md#goal-transport-read-only).
`goals.py` validates the session, revision and target, weights eligible Annex candidates, can
put a high goal in the lead and bounds an Authority wait without progress. Ownership at
acceptance, ability to launch and eventual ownership are different checks.

Follow the same session, faction, revision and village from proposal through publication,
`gack`, `gfx`, order and owner change. Check stale provider responses, invalidation, expiry,
replacement and reload. A provider budget decision can precede rejection by the game. A rise
in total structures can come from an unrelated capture. Attribute success to the named target.
On provider silence the local rules must remain usable. Keep provider calls outside the game.

**Adviser operations (v3).** `goalspec.CAPABILITIES` lists every operation with its game-side owner or the reason it has
none; the digest advertises only what the build's `gcap` reports. The game owns restrictions, the delegated faction,
spending ceilings and obligations: a provider cannot grant itself access or clear an emergency response, and advice that
expires withdraws only future voluntary work.

- Supported: capture goal; `forbidDeclaration` (voluntary declarations only). Its writers, all behind `aimod_rpban`: the
  pair decision's `war()` (every proposal source: dmz, pguard, bk), the order-war closure, and the veto of vanilla hostile
  operations in `ops.py`. Not covered, so never promised: treason by an army at peace, an incoming forced war, a vanilla-run
  actor, and any new declaration writer a later change adds without calling `aimod_rpban`.
- Unsupported (no owner, so not advertised): preference and objective (nothing reads them); no gifts, no Intel transfer, no
  assassination (`trade.py` and vanilla `Trading.regularUpdate` / Spying start without a gate); "avoid economic victory" in
  its three scopes: *devalue* the route (no ranking owner), *exclude* it from finish choices and route spending
  (`victory.py`, `choam.py` have no adviser input), *ban purchases* (`buyShares` is reached by `choam.py` `_stake_buy` and by
  vanilla `checkCHOAMShares` through virtual dispatch with no veto, so a ban would be false). Each becomes supported only when
  every writer it names is covered.
- Requests: `probe` only; `proposeTrade` and `allocateBallot` return `unsupported` at admission until their owner registers
  (see [Requests (v3)](TESTBED.md#requests-v3)).

## 6. Implementation rules

- Prefer an existing engine hook when it preserves bookkeeping. If a rule takes over a decision,
  identify which vanilla writer yields and when it resumes. Respect human control and
  `VANILLA_FACTIONS` at both tick and wrapper sites. Preserve generic behavior for unknown mod
  content. Resolve data by name and check availability before applying faction-specific logic.
- Separate observation, decision and dispatch where state changes. Validate before mutating.
  A trap cannot roll back a stopped order, paid operation or accepted command. Fall back to
  vanilla only where replay is safe. After partial execution, reconcile the actual result.
- Reuse the current scan or event hook. Filter cheaply before expensive forecasts. Avoid
  rescanning every army for each candidate on every tick. If caching helps, scope by faction,
  target, horizon and relevant state changes. Bound per-entity memory and clean it on removal.
  Measure frame size, runtime and log volume separately.
- Log transitions and actionable refusal reasons with stable IDs. Throttle repeated observations
  while preserving attribution. Follow the [log contract](LOG-CONTRACT.md). Instrument a missing
  transition before inferring it from a quiet log.
- Change one causal mechanism at a time. Follow the [repository workflow](../README.md).
  Use the shipped behavior and compare revisions. Keep scenario configuration separate from AI
  policy. Preserve the named module boundaries and both boot targets.

## 7. Review checklist

1. What decision failed and which alternative could have improved the outcome in time?
2. Which owner changes it? What prevents a second writer, stale claim or retry loop?
3. What information could this faction know? Which units can actually arrive and pay for the trip?
4. What makes the plan continue, pause, resume, finish or release? What if the target vanishes?
5. What proves the change worked? Name one outcome and a cost that could erase the gain.
6. Which evidence is available? Separate source inspection, offline correctness, live coverage and
   matched gameplay results. Record unobserved cases as inconclusive.

For example, evaluate a pressure fix by **enemy objectives completed and retained per game hour**,
with losses and home territory as costs. Also report opportunities, launches and cancellations so
fewer attempts cannot masquerade as better execution. Use normal-resource runs for economic claims
and boosted setups for the mechanism they exercise. A blocked victory mode cannot measure win rate.


### Trade (rules/trade.py)

**Pacts we keep (rules/pactkeep.py `war_intent`).** An agreement (Trade / Research / Political) is a price with a life: 10 Authority at the send and 10 % of both parties' Authority production per active treaty (`TreatyUpkeep`), against a gain (Trade: +3 Solari per outpost, +3 % Solari) that accrues over the whole life; a war ends every treaty of the pair. The `tc` of a `dsend` is an Influence quote for ImproveRelations, never charged to an agreement or a resource trade (pivot4 20261217-223125: Harkonnen's Influence did not fall at its three Trade Agreement sends; its `aup` fell 0.72 each). So a faction that already holds a war decision on a pair (a war proposal live, or the WAR wake record `pw0` the dispatcher set when the engine refused the war, which names the legal date: PeaceGracePeriod = 10 days = 300 s after a truce) neither offers an agreement to it (goods pass, `tdec` none why `war`) nor accepts its offer (`aimod_tin`, `tin` refuse why `war`): the pact would outlive neither its send cost nor its upkeep. The reading is our own pair maps only; the wars on the merits (dmz, guard, base-kill) are unchanged and a resource trade (an instant swap, nothing lasting) is never refused for it. What this cannot see: a war decision that forms after the pact (Fremen's dmz war on Harkonnen at g3385, 365 s after its g3020 agreement, had no live proposal before g3385), and the other side's private intent (pivot4: Atreides held a dmz war decision on Harkonnen from g3005, waiting out the 300 s window, and accepted Harkonnen's agreement at g3140 and the war ended it at g3310: the acceptor's reading now refuses that offer, the sender cannot know). A pact is not given a break-even age: its two prices are in Authority, its gain in Solari, and the data has no rate between them; the known date of the war (the wake time) is the only horizon the engine states.

**ForcePeace that ends at once (killplan 20261217-221611, Atreides on Smugglers g3210, 130 Influence, 4 s).** Not a purchase rule: the pact was legal and the engine's PeaceGracePeriod (the pair's `lastPeaceOfferingTime` + 10 days) kept Smugglers' base-kill war on Atreides blocked (`pdec` blocked why bk r 28 at g3210.13). The end was treason by Smugglers' own army: `focus.build_focus` released the group on Arrakeen ("gone", `fgrp` end) and gave army 54026 `ArmySiege` on Arrakeen at g3210.126 (`dact` Success, 0.05 s after the peace; `canBeAttacked` does not read the diplomatic status), the army hit, `Faction.onHostileAction` set War at g3214.2 (`dstat` Peace to War with no `dwar`, `dtend` ImproveRelations age 413). Fixed in two layers: ce85588 (the released-army siege tests `areAtWar` in rules/focus.py) and the central treason guard (section 5: `commands._do_on`, micro's Attack site, checkActionOrder, the order-completion wrapper), so no order of ours or vanilla's re-issues a hostile command on a faction we are not at war with. With the siege order fixed the purchase buys 300 s without a declared war and every order against us cancelled; whether that is worth about 134 Influence is a live question (the base's fall time against the 300 s), not decided here.

The Spice shortfall is the first autonomous trade. Each faction projects its Spice at the next tax: stock (escrow has left it, an unanswered offer adds nothing) plus the harvest (the NET Spice rate `getCachedResNetProd`, not the raw `getCachedResProd`: choamcouncil 20261217-233212 Harkonnen's stock sat flat at 309-353 for the last 210 s before the g2251 tax, the raw rate projected 3.8 / s, the need read 134 instead of ~410, one 40-Spice deal went out, then Smugglers (the only partner with Spice above its tax, Atreides at war, Fremen below its tax) sat inside TR_RETRY from that settled deal; tpay ok 0, no ImperialTaxPaid, the stock went to 8), conservatively at TR_HARVEST of it, against `getCurrentContractCost`; a gap inside TR_WINDOW is published as an expiring need (map `tneed`: amount, deadline, consequence `tax`, owner `trade`). A gap only the conservative case shows waits until TR_LATE: the harvest may close it. Partners are the rivals not at war with us, not the leader our victory response targets, with Spice above their own tax; the ask is sized to the gap and capped at TR_SHARE of that surplus (a partner that cannot cover the credible gap alone is still asked when all partners together can; an offer that settled at the send frees the pair for the next one, so a gap larger than one share is filled in steps, at most TR_TRIES per tax); acceptance is the vanilla weight rule (checked with the engine's `recalcWeights`) divided by 1 + refusals counted from the pair. We give the resource furthest above its keep (TR_KEEP_*; Influence only above the council reserve), bounded by TR_PEN_W. One executor (`aimod_texec`) builds and sends; the incoming wrapper reads the same gap and the council reserve and refuses through the engine what would deepen the shortfall or spend the ballot.

**Spice exchange hold (`rules/trade.py` `build_spice_hold`, wraps the `checkSpiceExchange` call in `ResourceManager.checkResources`; row `spxhold`).** Vanilla sells the share (1 - trade ratio) of the raw Spice production for Solari (`Contracts.getOutcoming` / `getIncoming`; `Faction.updateResource` adds it to the CHOAM market receipt). `checkSpiceExchange` (raw production = `getCachedResProd`, Solari rate always above the interesting rate) sets the ratio to `missing / (production x time left)` with `missing = cost x storedSpiceMultiplier (1.1 / 1.15) - stock`, and to 0 once production x time left < missing: everything is sold. That test counts the buffer, so it gives up while the tax itself is still reachable. choamcouncil 20261217-233212 Harkonnen: `tneed` g2050 stk 309, cost 723, rem 200, raw 1.93 / s, credible gap 28 (the buffer made it 70-100): ratio 0, net Spice ~0, stock 309-353 to the g2251 tax, taken whole (`Contract.nextContract` -> `doUnpaidEffects`), `tpay ok 0`. The earlier slope fits vanilla's floor (g1530-1890 +1 / s at raw ~3.8 / s x ratio ~0.26). After vanilla's call the ratio is raised to `need x (1 + SPX_MARGIN) / (production x time left)` with `need = cost - stock` (no buffer), and to 1 when that exceeds 1 only if production plus the partners' pooled share (rivals not at war: Spice above their own tax x TR_SHARE) covers `need`; otherwise vanilla's ratio stands (a tax nothing can reach is no reason to keep Spice the engine takes whole). Never lowered; a stock that covers the tax leaves vanilla's ratio. Not explained: Harkonnen's Spice -270 with Solari +2.2k at g1903-1920 (no row; Smugglers had two Solari lumps of +840-900 with no Spice change at g1560 / g2040, so a lump is not by itself a Spice sale); the hold does not cover a stock event.

Goods pass (`rules/tradegoods.py`, every TR_GT s while the tax holds no need; the Spice tax keeps the pass back as a priority, not an engine limit: the engine allows one send after another): Influence below the council reserve, then Solari / Plascrete / Intel below the faction's own goal band (`compareGoals` stockGoal < 0) is the need, taken in turn: one offer per pass, a need offered for within TR_RETRY is skipped for the next short one (map `tnds`, row `tneed` res / own, `tna`); the no-deal plan is `wait` (a goal is undated) or `sell` (Spice above TR_SELL_AT of its cap is wasted: the part above 0.75 of the cap and TR_SELL_KEEP x the tax is offered for the need, else Solari). A deal over TR_GOOD_W is not sent; its terms go out as a `tquote` row (the adviser's menu). With nothing to buy or sell an agreement is offered alone: the treaty whose `linkedResource` has production under the goal band, unlocked, not active, Authority above TR_AUTH_MIN, no capture waiting on Authority. Authority itself is never an ask (not tradable). Acceptance per pair = (accepted + prior x TR_ACC_N) / (accepted + refused + TR_ACC_N), prior 1 for an AI and 0.5 for a human; a pending offer's silence is half a refusal. An incoming offer we refuse makes its sender a counter-proposal candidate for TR_CTR_TTL (`tlink` joins the two offer ids). For mod factions `Trading.checkSavingTrade / checkIntentionTrade / checkDumpTrade` are replaced by nothing (the only callers of `doTrade`); a VANILLA_FACTIONS faction keeps them. The adviser's `proposeTrade` request (`aimod_treq`) takes its terms exactly, refuses a war, the plan's leader and the Spice tax / council reserve, and sends through the same executor. Not built: a raid as the no-deal plan (no engine reading of a raid's yield against a stock gap), a Research Agreement for a dated development (research costs Knowledge speed only: the production goal is the only trigger), partner-side acceptance for a human from terms (only the pair's history).

### Council ballot timing (commit hold, tentative reading, top-up)

Engine (decompiled): `Politics.serverFrameRegularUpdate` -> `checkAction("Votes")` runs the closure (`checkVotingResolutions` + `placeVotes`) and `commitAction` in the same call; `implInlineCommitAction` answers `Invalid` for a phase string that is not the current state's and `AlreadyCommited` after; `placeVotes` re-spreads the whole usable stock on every call that finds >= 10 votes left. Every ballot is readable at once, so an early voter's ballot was final before it could see the others. `rules/council.py build_council_commit` holds an AI faction's Votes commit (original called with an empty phase) until every AI faction that can still commit has placed its ballot this council (marker `cnvt` = this council's number, set at a faction's first `placeVotes` call); then the first uncommitted AI faction in the list commits per turn. No clock: the first release (council time left <= CN_COMMIT_S + CN_COMMIT_GAP per faction, 0152d5b) froze killplan 02:45 (5ef16ad) at the first council: `LandsraadState.isEnded` ends the Votes phase on the clock only in a timed (multiplayer) council (`checkEndTime`), the phase lasts 300 council s at the fast config, and the driver stops a match whose game time stands still 75 s. Every AI faction's `placeVotes` runs in the closure that precedes its own commit, each AI update until it commits, so the release needs nothing but those calls. The first `placeVotes` call of a council (marker map `cnvt`) is the whole logic; later calls skip vanilla's re-spread and the assessment and only run `cut` / `topup` / `lost` (rules/councilsteer.py). A faction that has placed a ballot but not committed counts CN_TENT_MARGIN (not `getFactionVotesLeft`) as what it may still move onto a choice (`_pending`): an idle Influence bank no longer keeps an early voter's ballot whole. `topup` raises a short paid ballot by at most CN_TOPUP_MAX only when no faction that can commit is left, within the stock less the reserve (else undone); `cut` / `topup` run before `lost` (ea8081c ordered `lost` first; the order only matters now that an affordable raise can win a ballot `lost` would drop). Changed afterwards: the next paragraph.

**Governor race, 2026-12-18 (govlead `012646`: the deniers were late, then deadlocked, and the pursuer overpaid).** (1) *Block in time* (`councilsteer.emit_outbid`): the gate no longer waits for the Governor charter to reach CN_CHARTER_MIN 50; below it a denier judges the race on the score the leader (the deny's public target) can still reach before the lock (`emit_pursuer_reach`: its own increment, its Influence / CN_INV_COST clicks, one per pass, `ceil(days) - 1` passes), so a block starts while the coalition's reach (`emit_reach`, kept: 83381a1, pivot4 C6) still beats the target. The run: score 27 with eight days left, reach 105 against 28 (winnable); at 52 four days before the council, 27 against 53 (not). (2) *Pooled deny* (`council.py`, `cvs_fre`): when no denier covers the margin alone, the old rule (6214920, which replaced the all-in of df1c106 / 7fd46cf; pivot4 C8: the first voter paid 190 of 190 for a margin its votes could not cover) cast income votes only and assumed the next would pay, so at council 1 three deniers with caps 1300 / 1244 / 1200 against ~1455 paid nothing (Atreides 100 / Smugglers 50 / Fremen 0 votes against 1523, the leader won with 1250 Influence). Now the public pool (`pl` / `nd`: factions publicly at war with the leader that have not run their ballot logic this council, `cnvt`, and are not an apparent ally with a recent defection) counts: when this faction's cap + `pl` covers the ask, it pays an equal share (`ask` / (`nd` + 1), up to 10), at least `ask` - `pl` (what the others' caps cannot carry) and at least the free votes (row `fl` `pool`). Later deniers see these votes on the open ballot and pay the rest in the order they vote, so the last covers what is left; when the caps together fall short it is still the free-only ballot of 6214920 (C8 kept: the pooled share is paid only when the whole ask is reachable; nobody's private plan is read). A faction that already voted is final and no longer counts as pool. (3) *Pursue sizing* (`councilpool.emit_pursue_ask`): the Governor `pursue` ballot runs on the first `placeVotes` call of a council (later calls only trim), when the deniers have usually placed nothing, so it asks for the opposition's reach: the best other choice's open votes + what the factions publicly at war with us that have not committed may still cast (the deny pool's public test, never `cnobj`: CN_TENT_MARGIN once its ballot ran this council, `getFactionVotesLeft` before; a neutral bank is not opposition) + the tie-breaker + CN_PURSUE_MARGIN, in steps (row `fl` `size`), replacing vanilla's ballot even by fewer votes; a reach above every vote we can take keeps the all-in (`fl` `reach`: a coalition's stock is only potential, govlead won 1523-219 with it; paying less loses for certain). What the stock holds above the reach defends the tenure at the next council (govlead: 1250 of 1250 against ~150 opposition, 210 left, LossOfRights lost 343-335 with the Political win ~300 s away). This overturns the all-in the TESTBED documented as intended; no earlier commit chose it against evidence. The reserve exists only where the reach is within what the pursuer can take. (4) *Leader's votes to come* (`deny` `ld`): a leader whose ballot is on this resolution counts CN_TENT_MARGIN, not its whole `getFactionVotesLeft`, like any placed ballot (`_pending`, 0152d5b). Guess: CN_PURSUE_MARGIN 200. Live check: govlead, `block` rows before the score reaches 50; at council 1 `vote` rows `fl pool` with `want` summing to the ask, or a `pursue` row `fl size` / `reach` with `want` below `cap`; the pursuer's `cnpay` `inf` after the count and its `hold` ballot at council 2.

