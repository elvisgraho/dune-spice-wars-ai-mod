# Mechanics and evidence for four-player match reviews

Companion to [the implementation plan](STRATEGY-FEEDBACK.md). Reviewed against the local 2.2.8.33028 project at `1b0fb5b`. This is a specification for the reader. Proposed observations are absent unless identified as existing rows.

## What the evidence can support

The review used the effective and original CastleDB sheets under `work/`, the current rule emitters, [engine notes](REVERSING.md), [trace configuration](../testbed/ailog.json) and archived observations. The two data copies agree on the hegemony, resolution and development sheets. The mission differences concern Supply Drop. Check historical build metadata before applying today's definitions to an old record. [Shiro's release notes](https://steamcommunity.com/app/1605220/allnews/) identify the version. No player guide supplies a rule below.

For the 20 most recent logs through 20261217-125641, ten lacked archive metadata. In the ten verified files all ten contained council results, market observations, mod purchase decisions and operation candidates. Nine contained research steering changes, three council actions, one assassination survival changes and four runtime traps. These are counts of files containing row kinds. They measure observability across different builds and scenarios. They say little about how often an AI should act.

The following cases use original file lines in `work/logs/20261217-*.log`. The four named files each had one session and no dropped rows among the inspected kinds. Record IDs must use the full content hash and line in production.

## 1. Coalition credibility and the Landsraad

Built: a coalition partner is a faction publicly at war with the leader our plan names ([pairs.build_pair_stance](../tools/rules/pairs.py)); Diplomatic Congresses in [council.py](../tools/rules/council.py) picks its candidate by a public rule and counts only votes already on it, logging possible but uncast votes in `pl`.

`cnact` vote rows log our rule ballots' choice (`ch`), counted supporters (`sk`), uncounted votes (`pl`), capacity and fallback (`fl`); vanilla and human ballots stay unlogged. Keep the actual private choices for retrospective comparison only. An internal plan flag is privileged evidence. Do not treat it as a communicated agreement, or let a report suggest reading more rivals' private state. Evaluate vanilla opponents and humans separately where those internal flags do not exist.

**Trace a ballot from preparation to consequence.** Join by session, council number, resolution and player. For rows lacking a council number use the observed agenda and voting phase, or leave the join uncertain. Follow eligibility, retained Standing, charter ownership, agenda investment, available votes, actual choice and Influence paid, final margin, application and expiry. Use `cnest/cnobj/cnact/cnf/cnv/cnr`. Add agenda and vote-choice observations where missing. Include Minor Houses and competing choices. `cnv.w` only identifies membership on the winning side. A losing faction's preferred candidate is often unknown.

- **094555-c2e1c114-27d763ab71**, lines 20560–20562, 30311–30330. Atreides received 750 Influence in a bundle from Harkonnen at g838. At g1200 Harkonnen cast 880 for the losing side. Atreides, Fremen and Smugglers cast 350, 340 and 160 on the winning side. Governor was denied 922–921. Fremen had `acc=false`, zero vote income and paid 340 Influence. Infer voting capacity from `us` and actual ballot data, never from seat or faction alone. The trade changed available resources. Establishing that it flipped the vote requires the intervening ledger and alternative spending.
- **114800-03ee91ff-b66a8ee17f**, lines 75080–75122. Challenger capacities were 224, 150 and 105. All three requested zero votes. Atreides won Diplomatic Congresses 293–48 and three wars became peace in that tick. The combined 479 was an upper bound. Distinct choices, competing needs, distrust or deliberate help for Atreides could invalidate a joint alternative. The current rule counts only votes already on our candidate, so this ballot would still go unfunded; the cost of that distrust is open.

For each swing voter replay the tally with its votes removed, then with one affordable legal change to a named alternative, holding everyone else fixed. Respect vote increments, locks and known tie rules. If the choice or tally is incomplete, report bounds. A pivotal ballot establishes immediate leverage. It cannot establish who would have eventually won. Check whether a less expensive ballot preserved war funds, a peaceful annex or another resolution.

**What to tell the patching agent about 094555.** Holding the other votes fixed, ten fewer votes on the winning side would change 922–921 to 912–921. Each of the three deniers individually mattered. That does not establish a stable alliance. A fourth-place player could have changed the outcome by simply withholding support. Before making a patch, check which votes were visible or locked when each actor committed, how much insurance each could afford and what else that Influence could buy. Compare a case where an ally withheld support with one where unnecessary insurance cost a later opportunity.

For each social forecast store observer, prospective partner, exact requested action, beneficiary, rival to be harmed, expiry, observed incentives, support already locked, support merely expected, exposure if withheld, fallback and observed delivery. A truce guarantees only its enforceable effects. A verbal promise, if actually available, is evidence of a signal. Only compare behavior against the terms actually offered. Keep an unobserved private agreement unknown. In human games distinguish observed kingmaking power from an inferred desire to choose the winner. A trailing player opposing A repeatedly while changing beneficiaries is evidence for an anti-A preference, also consistent with A repeatedly being the greatest threat. Look for an occasion where those explanations predict different actions.

**Political deadlines.** The default Governor duration is 30 days, Kanly 25. Distinguish eligibility from nomination, election, holding and surviving a challenge. The ordinary Governor data requires 450 Standing and a charter for non-Fremen, with separate territory and sietch conditions for Fremen. Read engine eligibility for overrides. Loss of Rights concerns charters active at the council start, so check the award time. Track what the council actually changed for all four players, including forced peace, tax terms, research speed, share restrictions and military availability.

## 2. CHOAM, trade and the cost of blocking a rival

Economic victory requires **strictly more than half**. For integer shares the immediate additional requirement is `max(0, floor(total / 2) + 1 - owned)`. Include the open pool and Minor Houses in total. Separate a fixed-denominator transfer from a new issue, a sale, an elimination and a resolution. The forecast `need` includes expected changes and can exceed today's shortfall.

Built: `choam` rows carry `can5` (the 5-lot the mod buys) beside `can` (vanilla's 20-lot), and `_stake_buy` buys `min(5, open)` so it can take the last shares. Distinguish `stake`, `route`, `bid` and `block`. A blocking purchase can remove the last affordable supply without lowering anyone else's percentage. Check how long it mattered, whether other holders sold, and whether the buyer lost a more valuable use of cash.

- **094555**, line 160356. Smugglers held 755 of 1,608 shares. They needed 50 at the current denominator, the forecast said 74 and only two were open. The boot enabled Political alone and the planner showed `en=4`. Classify this as market activity. No economic win was available: even a 2-lot cost about 411 against 696 Solari, and the 435 to 755 rise had no mod buy (vanilla 20-lots).
- **125641-147ef1e9-0ceed9afc2**, lines 23305, 23358, 23530–23792. Harkonnen had eight villages, won CHOAM Negotiations and Solari rose from 5,036 to 7,396 over adjacent economy samples. The resolution grants 300 per controlled village. The observed net change is consistent with the grant plus other flows. The next mod buy check declined on price; once the quote fell under the stake ceiling, six 30-share stake buys took 5,947 Solari by about g1415.

Built: `chtx` rows (one per settled transaction from the engine's own records: source mod / ai / human, lot, price) and `choam` deltas (`dk` buy / sale / dil / tot, `dsh`, `dtot`, `dopn`, `dsol`); Portfolio Scrutiny shows as `can` 8 and `dsol` 0 on a sale. A buy/sell trace in `ailog.json` is impossible (vanilla buys through virtual dispatch). An unmatched change stays unattributed.

## 3. Research, construction and converting an advantage

[research.py](../tools/rules/research.py) raises scores for two specific requests. Campaign requests main-base damage and the Hegemony route requests lower outpost costs. Vanilla still makes other development decisions. A missing `rsteer` row cannot diagnose idle research. It logs changes in the steering choice, not every start or completion.

- **125641**, lines 35319 and 71023. Harkonnen selected a three-item Support Structures chain at g1933 with a 36.18-day forecast and 58.92 days available. The next `have` observation at g3304 is 45.7 days later using 30 seconds per day. That is a reason to check timing. The row does not identify a completion instant or prove why the estimate differed.
- The current candidate resolver finds neither requested effect for Atreides and no generic outpost discount for Smugglers. Their replacement developments can instead affect peaceful annexation or pillage penalties. Preserve `tree`, `have`, `late`, `nospeed` and no request separately. Recompute from the applicable faction tree and active pack.

Observe queue start, interruption, prerequisite, completion, net Knowledge, modifiers, grants and first useful action. Reforecast on significant changes including Scientific Congress or Economic Investigation. Distinguish a late request from slow production, a queue override and a timely unlock that nobody used. Check the displaced research branch and whether the unlock arrived before the last viable launch.

For buildings, districts, equipment and units follow `esteer/wrank/bres/bstall/gear` through actual construction, activation, upkeep and useful output. A score or accepted order proves little about completion. For example, did water allow a valuable annex, an airfield enable a timely defense, or command capacity produce a force that reached the front? Separate temporary disruptions, resource caps, occupied slots and true shortages. Use real start and completion observations where snapshots cannot identify the cause.

## 4. Assassination, agents and counterintelligence

Treat assassination as an elimination pathway. Removing A can hand the race to B. Record whether the attacker could exploit the removal or instead needed the victim alive to contain someone else. Include the price of moving agents away from intelligence, economic support or counterintelligence, and the risk that visible aggression creates a new coalition.

The current mission rows list target infiltration 3 plus level 1 in Field, Guild, CHOAM and Landsraad, with base costs of 500 Intel and 1,000 Solari for Assassination. Infiltration Cells lists 100 Intel and Cell Search 200 Solari. Use actual engine quotes, modifiers, legal targets and continuing upkeep when assessing feasibility. [Operation purchases](../tools/rules/opsbrain/buying.py) and [slot handling](../tools/rules/opsbrain/slots.py) expose portions of this process.

- **Offense.** Capture target evaluation, agent assignment, cells established or lost, funding runway, start, progress, detection, assassin arrival, interruption, withdrawal and confirmed elimination. A candidate in `opbuy` proves neither a purchase nor a launch. Record what the attacker knew about defenses at the decision.
- **Defense.** Group `opsurv` as a bit mask. Detection is bit 1, started search bit 2 and held search bit 4. Join `opcell/opcfail/opvan` to actual search region, coverage and result. Keep multiple attackers distinct. A lost detection flag cannot establish that a search found a cell. Track which defensive or campaign operation lost its slot.
- **103134-9f2d54ab-44962712e7**, lines 141923–157734. Harkonnen first appeared with mask 3 against Atreides at 20% progress. Five Cell Search launches followed across four zone IDs (51, 42, 25, 27, 27). The last observed detected progress was 68%. Detection then disappeared. Treat this as one observed threat with repeated searches. Check `zs/zid` even when `s` is null. The repeated zone could reflect a changed cell, an unsuccessful search or redundant targeting. The log lacks a conclusive termination reason and has 121 healing traps, so keep it out of strength comparisons.

## 5. Hegemony, supply and resource deadlines

Compare `vheg` projections with completed captures, ownership duration, tax settlement, passive production and unexplained residuals. The [victory forecast](../tools/rules/victory.py) reads the running map's village and tax value from `HegemonyData.getValue` (the testbed `AllFactions` map pays 800). Special-region value and research modifiers are unverified. The base tax reward is 1,000 and the report interval 25 days. Account for modifiers and scenario grants.

**125641**, lines 105104–108886. Atreides reached 29,257 with a payable tax projected near g4480. The projection held (`td=0` at g4480, blocked Hegemony crossing at g4501). Trace back through spice stock, contract amount, harvesting interruptions, sales, trades and defense. A raid arriving after payment could be a timing failure even if it won its battle.

For each attack reconstruct reachable power, supply, transport, weather or worm disruption, reinforcement, recovery and lasting effect. Separate depletion of an army from loss of ownership, interruption of production and temporary diversion. For every expensive defense ask which other front or vote became vulnerable. Match faction-specific advantages to the enabling condition actually present, such as a sietch relationship, an underworld headquarters or an additional base.

## 6. Experiments and agent handoff

Run the existing [Governor](../testbed/scenarios/govlead.json), [tenure](../testbed/scenarios/govhold.json), [market](../testbed/scenarios/choamlead.json), [cooldown](../testbed/scenarios/choamlead-cd.json) and [close race](../testbed/scenarios/closerace.json) exercises for coverage. These isolate particular routes. For proposed joint cases change the starting situation and leave the AI free to choose.

1. Make a fourth player pivotal (scenarios `pivot4` / `pivot4-b`). Compare a recoverable deficit with a narrow finish window and vary which rival inflicted a recent loss. Include cases where the apparent partner cannot vote, can fight but cannot arrive, or has its own near finish. Measure reliance on unconfirmed help and the cost of unnecessary distrust. A scenario that forces an action tests response only.
2. Put a council, a market opening and a military deadline close together (scenarios `choamcouncil` / `choamcouncil-nomil`). Follow one scarce resource until it becomes decisive. Repeat with the less urgent demand removed. Compare whether commitments change, whether the threatened outcome changes and what the actor gives up.
3. Exercise simultaneous assassination detection and campaign demand for a full operation bar. Vary actual coverage and liquidity. Observe survival, delayed campaign cost and who benefits. Avoid fixed expectations about the chosen operation.

For every case return the decision owner, objective, time remaining, what was known, what depended on someone else, actual support, immediate effect, later beneficiary, best competing explanation and the smallest discriminating experiment. With incomplete evidence, return the missing observation and an example line. Grade the mechanic only when exercised. Keep social and map variation separate when confirming improvements.

Method references for opponent diversity and uncertainty are [Leibo et al., ICML](https://proceedings.mlr.press/v139/leibo21a.html) and [Li and Wellman, IJCAI](https://ijcai.org/proceedings/2024/17). Use the existing runner for matched comparisons. No learning framework is required.
