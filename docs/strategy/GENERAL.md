# Strategy knowledge: all factions

Expert play knowledge for AI work, distilled from `docs/transcripts/` (tournament player guides and coaching sessions, 2025-26 patch). Not a player guide: each item says what it means for the AI. Implementable work lives in [CANDIDATES.md](CANDIDATES.md) (ids `C#` / `R#`); per-faction detail in the faction files: [Atreides](Atreides.md), [Harkonnen](Harkonnen.md), [Smugglers](Smugglers.md), [Fremen](Fremen.md), [Corrino](Corrino.md), [Ecaz](Ecaz.md), [Vernius](Vernius.md). Armory gear sets and operation priorities per faction: [ARMORY-OPS.md](ARMORY-OPS.md).

**Reliability tags:** **T** = transcript claim (expert opinion, numbers may be off by a patch; verify before coding), **W** = [fandom wiki](https://dunespicewars.fandom.com/wiki/Factions) (descriptive, may lag patches; raw wikitext via `api.php?action=parse&page=<Page>&prop=wikitext&format=json`, the HTML pages answer 402 to fetch tools), **D** = checked in `work/data.original.cdb` (wins over W and T), **C** = checked in code (REVERSING). Untagged lines in the strategy sections are T; untagged lines in "Reference" sections are W.

## Shared rules (W unless tagged)

Mechanics every faction plays by; the faction files list only deviations.

- **Time:** 1 game day ≈ 30 s (derived: D `Pillaged` duration 2700 s = W 90 days). Landsraad Council every 20 days; operations last ~3 days, a spying mission (to acquire one) 3 days, 3 operation slots by default.
- **Hegemony sources:** village 800 (small map) / 600 (medium) / 430 (large) (data `hegemony.ControlledRegions`; the testbed's 130-cell map reads 800 in `vheg`), special region +1000 on top, spice tax paid 1000, completed event 300, crafts workshop 8/day, Research Center main-base building +20% on tax and daily hegemony. Milestones: 2.5k main-base buildings, 5k elite units / air units / major buildings (+ faction bonus), 10k hero (+ faction bonus), 30k win.
- **Siege actions** (owner units in the circle pause progress):

| Action | Neutral village | Enemy village | Result |
|---|---|---|---|
| Annex | 1.5 days | 6 days | ownership; Authority cost below |
| Pillage | 0.5 days, 500 Solari | 2 days, ~1.5k Solari + production-based extras | **Devastated** 20 days (untargetable, -50% production, blocks Peaceful Annex; D); **Pillaged** for the pillager only: +100% Annex Authority for 90 days (D `Pillaged`, val 1, 2700 s) |
| Liberate | – | 6 days | village turns neutral; **Just Freed** 20 days (untargetable) |
| Sietch pillage | 6 days, 3k Solari + 40 Authority | | sietch devastated (no raids); Fremen restore: 150 manpower + 1k Solari + 10 days |

- **Annex Authority cost:** 20 flat + distance 5-100 from the main base + owned-villages term ≈ T × (3.5 + D/6) + enemy-village term ≈ 15 + (D/20) × T (T = villages owned, D = the distance cost); special region +30; then faction / development / Pillaged modifiers. C REVERSING "Annex cost" has the code formula (distance × attribute 952).
- **Conflict / Truce:** Conflict is the default (= `War` in code). A Non-aggression Pact (Influence, cheaper the longer the conflict) gives Truce; not proposable within 10 days of the conflict start; cancelling costs 50 Influence and isn't possible within 10 days of the truce. **Betrayal** (attacking a truce partner's units / main base / villages, a hostile operation on them, or a nuke): -100 Landsraad standing and **Traitor** for 20 days (0 votes, -5 Influence production, -50% spice exchange rate, +20% damage against the betrayed). Faction deviations: Ecaz, Atreides (Jessica), Corrino, Fremen (see files).
- **Sietches:** pillage or ally only (no Annex). Allying needs trading 4 water per trade until relation 100 (≥ 50: no raids on you), then 4 water + (Fremen: 1 Authority; others: an agent, and only in their own territory). Each sietch has one specialty bonus: Arrakis Heart (+2% production per special), Commercial Hub (+10% Solari), Helping Hand (+10% village production), Tool Makers (-20% upkeep), Arrakis Harvesters (200% of the Power of units dying on own land as Solari), Heralds of the Revolution (+50% militia health), Scouts of the Secret Paths (+10% unit health), Training Grounds (-30% recruit time), Arrakis Collectors (+10 Solari per treaty), Fremen Agents (-20% mission cost / prep), Fremen Brotherhood (2 sibling agents), Fremen Scientists (+4 knowledge). Attacking a sietch breaks a truce with Fremen.
- **Militia** (basic): 10 manpower, 2 days, 300 health, 4 armor, power 11, melee; disorganized under 30% health (+2 armor, -50% damage).
- **Nukes:** a Nuclear Silo (not Fremen) loads a warhead for 5k Solari / 10 days; launch costs 500 Landsraad standing, 4000 damage near impact, villages Devastated 5 days + Irradiated (-50% production) 20 days, main bases -50% armor 20 days; the landing marker is visible to all ~half a day ahead; a minimum distance from the silo applies. W notes its use against an annex of your village when close to winning.
- **Operations** (common): Probe Setup 50 intel (reveals a region, advances sietch detection); Defense Sabotage (data `MGearSabotage`; the kit's Defense Breaches is `MDefenseSabotage`, 500 intel + 500 Solari, Landsraad 2) 100 intel, Arrakis 1 (turrets / main base -30% power); Leave Order 100 intel, Landsraad 1 (enemies lose 100 Solari per unit in the region at the end); Supply Drop 100 intel, Guild 1 (+80 supply/day, no supply loss); Scavenger Team 100 intel, CHOAM 1 (25% of dying units' max health as Solari, +20% pillage); Decoy Thumper 200/200, Arrakis 2 (calls a worm here, protects neighbors); EMP Bomb 200/200, Guild 2 (mechanical units, batteries, main bases -50% attack speed, -20% speed); Administrative Burden 500/500, CHOAM 2 (target trains units and builds main-base buildings at -60% speed); Defense Breaches 500/500, Landsraad 2 (target main base +50% damage taken, -3 armor). Difficulty: all 30% detection; agent capture on detection 0 / 20 / 40% (easy / medium / hard). Infiltration Cell 100 intel; Cell Search 200 Solari (only while an assassination on you is detected); Assassination 500 intel + 1000 Solari, needs target info 3 + 1 in each other field.
- **Landsraad:** the council that votes resolutions; the Diplomatic Congresses resolution (`DiplomaticCongresses`, a faction vote, `Faction_ForceTruce`) gives its winner peace with every other faction, so it ends wars (Scientific Congress is an unrelated resolution). Great Houses vote by default; Smugglers join at 5k; Fremen have no seat, Standing or vote income but can still put Influence on a ballot (140258: 40-120 a council), and their only charter is the Governor's (docs/REVERSING.md, `getInterestLevel`). Charters sit in the middle slot.
- **Getting a charter (Governor, CouncilSpeaker, ...) onto a council's agenda (user, engine-checked: `LandsraadManager.investOnCharter` / `chooseNextCharter`, docs/REVERSING.md):** a charter is voted only if it is the council's one charter slot, and the slot goes to the eligible charter with the highest invested score (at least 50). The score comes from Influence spent on that charter in the Landsraad BEFORE the council opens (10 Influence a click, worth more points the earlier in the 20-day wait; refused during a council, in the last 30 s before one, and for an ineligible charter), plus a small random score every charter gets at each council's end. So wanting the Governor (or a prerequisite charter) means two payments: Influence invested on the charter so it is picked, then the votes (paid Influence above the vote income) to win the ballot. Rivals can keep it off by out-investing it on another charter, and then outvote it. Investing alone wins nothing; a charter that is picked and then lost wastes the investment and the ballot.

- **What the Landsraad can and cannot do to a Hegemony leader (data scan of `resolution`, `trait`, `resAction`, `contract`, 18 December, match 144005 where Atreides won on its 10th tax with a Spice margin of 110-132):** (1) *The Spice tax cannot be touched by any vote.* `contract` `ImperialTax` reads only its `duty` (`baseSpiceCost` 80, `costMultiplier` 1.2, `spiceProdTax` 0.3, cap 2500) and the faction attribute `Contract_CostReduction`, whose only source is the trait `Quest_Landsraad_ReductionTax` on a quest with `props.disabled`; no resolution, charter or resolution action grants, blocks or reroutes Spice or the payment. `TaxNegociations` ("Tax Negotiations") is a Solari upkeep -50% for its winner, no Spice tax. A missed tax costs only 20 Standing and 20 Influence. So a leader that can pay (and Atreides could) is not slowed by the Landsraad here; nothing here replaces taking its Spice production or its villages by force (untested: the Spice stock itself, `ImperialTax` is paid from it). (2) *No resolution cuts Hegemony directly.* The leader's jumps are the tax (+1000) and a village (+800, paid in Authority); the only resolutions that move Hegemony are `TerritoryContest` (councils 1-2, +500 per special region, to every faction) and `PortfolioScrutiny` (selling a CHOAM share gives 3 Hegemony, listed only once a faction is above 20000). (3) *A faction vote hits or helps only its winner.* Nature 0 (Malus) `ArchitecturalSurveys` (main base and Missile Batteries x1.5 damage taken, half power), `VehicleRegulation` (army power x0.8), `SaleIncentive` (-20 Solari per CHOAM share at the next council, no CHOAM bonus), `ControlledMarkets` (CHOAM Solari rate -1); nature 2 (Bonus) `ImperialPropaganda` (+30% Authority, the only Authority source, so the Annex that pays +800), `InfrastructureValidations` (building and village slot cost x0.5), `TaxNegociations`, `CHOAMNegotiations` (+300 Solari a village), `TroopInventories` (pillage x2), `MilitaryService` (Manpower cost x0.5), `SpacingGuildRessources` (main base armor, only for a damaged base). Each lasts 20 days. A yes / no vote with no candidate (`WaterRegulation` -1 Authority a village, `LaborRights`, `LandSales`, ...) hits every faction and cannot be aimed. (4) Vanilla's AI does not aim: on a faction vote the only interest above the default is 2, for its own candidacy on a non-Malus resolution whose `yesMeTypes` holds its type and for another candidate whose `noOtherTypes` holds its type and whose war status is not the default (REVERSING), and the default coefficient is 0 plus a random number: ballots of 0-20 votes while the factions held 200-300 Influence. In 144005 the Malus votes fell on Smugglers (ControlledMarkets, SaleIncentive, ArchitecturalSurveys) and Fremen (SaleIncentive, PortfolioScrutiny), never on the leader. The mod's leader ballot (docs/AI-POLICY.md "Leader ballot") aims them. (5) The Speaker of the Council's only data effect is one reroll a council (`Resolutions_Reroll_Flat`); Judge, Eye and Water Seller's Union give soldiers, agents and Solari per Water, none Hegemony or Spice, so keeping the leader off those charters (it held four in 144005) is not worth a ballot by itself.

**Where the transcripts don't transfer** (check each idea against these before coding):
- They describe 4-player FFA on Dune Medium between skilled humans. Our matches are AI vs AI plus one human, on testbed maps; other player counts, team modes and maps change the specials on offer (they rotate; Polar Sink is a Dune Medium constant), the spawn distances and the "3v1 the leader" dynamics.
- Plays often hinge on a councilor (Piter's cheap ops, Stakhanov's isolation, Jamis' liberation Authority, Paul's sietch Authority). Which councilors an AI faction has is unread (R2); a councilor-dependent idea is a no-op or harmful without that councilor.
- AI difficulty changes start resources and production (`faction@startResourcesByDifficulty`, `baseProductionsByDifficulty`): timings like "main base buildings by month 2" are human-Normal numbers.
- Humans read and exploit fixed behavior. A rule that always fires the same way (always turtle until X, always pressure Y at minute Z) is a free read for the human; keep vanilla's weighted random pick and hysteresis, and prefer graded weights to switches.

## Developments and treaties (W + D)

**Research cost (C, decompiled 2026-12-16):** knowledge for a development = floor(10 × 1.036^S × (1.036^k − 1) / 0.036), S = total development steps researched so far, k = steps of its tier (T0-T3 → 2 / 3 / 4 / 5, times the domain step-cost factors). Research days = cost / speed, speed = the faction's net Knowledge production per day × (1 + completion-speed bonuses) × 1.2 with a Research Agreement boost; 0 stops it. A fresh Military chain to Siege Incentives costs 20 + 33 + 50 + 73 = 176 at S = 0 and 359 at S = 20, 730 at S = 40 (each later pick dearer), so the same pivot costs several times more days late in the game. Players who decide that a clearly winning faction must be eliminated usually pivot to research Siege Incentives (user), but the research time scales with how far into the game and the tree they are, so it is no simple decision (`rules/research.py` makes it from the cost and the leader's ETA). Every development makes all later ones dearer (×1.036 per step). Discounts: a Research Agreement (D: +2 knowledge, +20% research speed on developments the partner has), a Landsraad resolution (cheaper Economy / Military / Statecraft techs), a completed single-slot main-base district (-15% on its tree; the expert "single-slot color = next tree" rule, T).

**Generic tree** (D effects; tier T0-T3; factions replace many nodes, see the faction files). Vanilla picks by data `aiWeights` per AI type (D; selection code unread, presumably like gear / ops).

| Domain | Development (D id) | Effect (D) | AI relevance |
|---|---|---|---|
| Economy T0 | Composite Materials | +10 plascrete; Maintenance Center | opening |
| Economy T1 | Advanced Engineering | +2% village production per building; Mason Guild; Trade Agreement | unlocks a treaty |
| Economy T1 | Modular Parts | +1 crew; Spice Silos; Harvester Works | spice |
| Economy T2 | Geothermal Condensers (`EnergyMarkets`) | fuel cell factories +10 / +5 output, +10% village production with one | water / fuel |
| Economy T2 | Insulated Valley (`EconomicLobbying`) | low-wind villages: buildings -30% Solari upkeep, -1 water | upkeep |
| Economy T2 | Riches of Arrakis | +10 Solari and +2% Solari per special | specials |
| Economy T2 | CHOAM Integration (`GridexPlane`) | next spice rate visible; CHOAM Branch; +1 CHOAM agent | CHOAM |
| Economy T3 | CHOAM Support (`StructuredWarehouses`) | shares -15% buy price, +0.1 Solari rate per share | CHOAM win |
| Economy T3 | Crew Training Program (`VeteranCrews`) | +2 crew, +20% spice | spice |
| Military T0 | Survival Training | Armory (gear slot 1); Military Base | gear (ARMORY-OPS) |
| Military T1 | Army Logistics | +10 water; gear slot 2 (generic; replaced for Corrino, Vernius at T1, Smugglers / Fremen at T2, Harkonnen at T3) | gear |
| Military T1 | Mechanization (`DefenseSystems`) | Fusion Plant; each faction's drone unit | comp |
| Military T1 | Recruitment Initiative (`CalltoArms`) | +5 CP, +20% manpower; Command Post | army size |
| Military T2 | Energy Efficiency (`MilitaryThreat`) | +30% fuel cells, mech units -1 fuel | mech |
| Military T2 | Parallel Training (`GroundCommand`) | +2 training slots; Military Academy; +1 Guild agent | remax speed; Vernius obfuscation target |
| Military T3 | **Siege Incentives** (`SupportStructures`) | +50% damage vs main bases; Solari per main-base damage | base kills (ARMORY-OPS Siege set) |
| Military T3 | Parts Production (`AirCommand`) | mech +20% health, regen ×1.5, -30% regen cost | mech |
| Military T3 | Military Propaganda (`HighCommand`) | +10 CP; +20% Authority while no faction fields more CP | Authority |
| Statecraft T0 | Intelligence Network | +10 standing per council when a resolution goes our way; agent recruitment ×2 | – |
| Statecraft T1 | Diplomatic Maneuvers (`DiplomaticManoeuvers`) | Minor Houses donation after each council; Political Agreement; Landsraad Quarters | unlocks a treaty |
| Statecraft T1 | Spying Logistics (`SpyingLogistic`) | assassins; agent recruitment ×3; Intelligence Agency | experts take it early (T) |
| Statecraft T2 | Counter Measures | Landsraad soldiers per Influence spent (≤ 100); +1 counter-intel slot | assassination defence |
| Statecraft T2 | Landsraad Support (`PoliticalStrength`) | +50 max Influence per Landsraad agent; +1 slot | politics |
| Statecraft T2 | Nefarious Contacts (`NegotiationTactics`) | assassins -50% cost; +1 infiltration cell | assassination |
| Statecraft T2 | Stealth Gear | 20% intel refund on ops in an enemy's land; enemy detection × 0.5 | ops |
| Statecraft T3 | Insider Trading (`SandDiplomacy`) | shares sell ×1.2, +1 Influence per share sold | CHOAM |
| Statecraft T3 | Spying Mastery | agent recruitment penalty per agent ×0.5; +5 max agents | agents |
| Expansion T0 | Local Dialect Studies | Annex cost ×0.85; +1 water per village | expansion |
| Expansion T1 | Lay of the Land (`LayoftheLand`) | +0.5 knowledge per village; Research Agreement | experts take it early (T) |
| Expansion T1 | Local Hubs | village buildings -15% Solari / plascrete; Investment Office | economy |
| Expansion T1 | Native Customs (`Paracompass`) | +20% Authority from Arrakis agents; sietch-zone villages Annex ×0.7 | Authority |
| Expansion T2 | **Outpost Logistics** | owned-village Annex cost term ×0.7; +1 Arrakis agent | the late-game capture enabler (T) |
| Expansion T2 | Valuable Trinkets (`WaterSellersContacts`) | sietch trade ×2; **Crafts Workshop** | passive hegemony |
| Expansion T2 | Civilian Defense Force (`SpectralImaging`) | +1 militia slot, militia +150 health; airfield upkeep -50% | defense |
| Expansion T3 | Border Defense | +1 MissileBattery per village, militia +1 armor | defense (turret-steer's battery cap) |
| Expansion T3 | **Wonders of the Desert** (`WaterTrade`) | specials +30% production, Crafts +30%, no special-region Annex penalty | specials / hegemony |

**Treaties (D, W):**

| Treaty (D id) | Needs | Cost | Effect |
|---|---|---|---|
| Non-aggression Pact (`ImproveRelations`) | Conflict | 150 Influence (D; cheaper the longer the conflict, W) | Truce; **breaks current sieges**; +4 standing per council while active; breaking the truce in any way cancels all other treaties and returns to War (D) |
| Research Agreement | Truce, Lay of the Land | 10 Authority | +2 knowledge, +20% research speed on developments the partner has |
| Trade Agreement | Truce, Advanced Engineering | 10 Authority | +3 Solari per village, +3% Solari |
| Political Agreement | Truce, Diplomatic Maneuvers | 10 Authority | +2 Influence, treaty upkeep ×0.8 |
| Upkeep of each of the three above | – | – | **-10% Authority production per treaty** (D trait `TreatyUpkeep`); Atreides with Jessica: none |
| Imperial Mandate | Corrino, 5k | 500 Solari | 2 Sardaukar lent for 2 months; Corrino +50 Solari per kill by the receiver |
| Harmless Gadget | Vernius | 100 Solari | receiver loses 10 standing, gets an Analytical Machine agent (Vernius +1 info level on it) |
| Tributary (`MilitaryPressure`) | – | 100 Influence, 30-day cooldown, not to Corrino | cancels a NAP; relationship -50 (other effects unread) |
| Guarantee of Safety (`AssassinationTreaty`) | any status | force cost 500 Influence | one-way: the faction that lists it on its own side GIVES (its running assassination of the other side ends, once, at the start); the other side is protected (REVERSING) |

AI relevance: every economic treaty costs 10% of Authority income, so a faction with several treaties expands slower (check the treaty count when an AI is Authority-starved, e.g. the Atreides 28-minute Annex gap); a NAP cancels running sieges between the two (built: treaty scope); Guarantee of Safety is a paid answer to an assassination whose cells we can't find.

## Applying faction knowledge

These are player strategies and hypotheses. Check legality and available information for the actual
faction, councilors, technology and map. Read [AI policy](../AI-POLICY.md) for what the mod implements.
Observed faction tendencies can suggest what to investigate. They cannot establish an opponent's intent.

- Verify that a bonus is active and whether combat stats, terrain or cover already include it.
  Apply a missing effect once, at its source. Compounding a faction multiplier with that same bonus
  distorts both launch and retreat.
- Tie an opening preference to the constraint it solves. Reconsider it when scouting, technology,
  resource pressure or a victory deadline changes. Keep profitable alternatives available.
- Use the questions below to compare actions. These identifiers also appear in the faction notes.

| Situation | What could change the decision? |
|---|---|
| O1 Stop a win | Which route and scoring event threaten us? Compare the earliest effective counter with the time to finish our own route. Only a target that affects the race merits extra risk. |
| O2 Defend | Which assets can still be saved? Compare arrival with remaining occupation time and leave unrelated forces productive. |
| O3 Opportunity | Can the available force finish before relief arrives and still cover home? An unseen enemy might be returning. |
| O4 We lead | Identify what a coalition can deny. Reserve only the force and resources needed to protect the next scoring event. |
| O5 Stop a base kill | Compare the attacker's likely gain from elimination against the cost and timing of intervention. A distant siege may be over before help arrives. |

## Tiers and timing (meta consensus)

Smugglers S (no weak phase, best army micro, Comms Jam), Atreides ≈ Corrino A (Atreides: peaceful annex + ceasefire closes games; Corrino: quirk economy, strongest army mid/late), Harkonnen B (strong army and ops, weaker passive hegemony), Fremen / Ecaz / Vernius C-D (Fremen: no airfield / nuke, weak late mobility; Ecaz and Vernius: very weak early). Weak-early factions (Corrino, Ecaz, Vernius, partly Atreides) can be killed in month 2-3 by an aggressive neighbor (Smugglers, Harkonnen, Fremen) unless someone bails them out. Experts mostly don't do it: the aggressor falls behind the other two players while it fights (that cost is the counterweight to C7).

## Game phases (hegemony)

| Hegemony | What happens | AI relevance |
|---|---|---|
| 0-2.5k | 2-3 villages (spice, plascrete, fuel cell), pillage the rest, scout with 3-6 ornithopters | opening: built (`siege-join` EARLY_REQ, spice × 2) |
| 2.5k / first tax | main base buildings unlock: experts build one as soon as 1000 Solari + 500 Plascrete exist, ahead of more harvesters or villages | C10 |
| 5k | elite units, air units, major buildings; faction 5k bonus (W: Corrino main-base deployment, Vernius patents / tech skip, Ecaz champion + garden, Fremen deep-desert control + thumper regeneration, Smugglers Landsraad seat + bounties, Harkonnen intel per pillage, Atreides resolution bonuses) | R4 |
| 10k | hero; faction 10k bonus (W: Smugglers main-base UHQs + 50% pillage, Vernius obfuscation, Fremen sietch main-base building, Corrino 2nd deployment by base kill, Ecaz votes / Solari, Harkonnen agent bonuses, Atreides charter rule) | R4 |
| 15-23k mid game | craft workshops (passive hegemony), bunkers, choose a win condition | C6 |
| 23-30k late game | the leader gets 3v1'd; close-out: banked Authority + "back-cap" villages captured right before a spice tax | C13, O1, O4 |

## Win conditions

- **Hegemony 30k** is the main one; going CHOAM or Governor while staying in the hegemony race is the expert default, because a hegemony leader can end the game first.
- Passive hegemony = craft workshops (Harkonnen: Symbols of Authority is only the unlock, data `Unlock_TBuilding` CraftsWorkshop, plus +1 Authority per oppressed special region; it makes no Hegemony itself. In the data the only Hegemony producers are the Crafts Workshop, Corrino's Main_Monument, the UHQ trait and Artist agents (+1); Harkonnen has the workshop alone (D, killplan 20261218-144005: `vheg` `p` 0 to 21.1k with one special village, Pelesek, annexed g4906); Smugglers: +1 per UHQ). Special regions host craft workshops; Scholarly on a special is the best passive source.
- **Close-out pattern:** keep 2-4 cheap captures in a safe backline (pillaged neutrals, blank villages; Harkonnen: instill-feared villages; Ecaz: sanctuaries), bank enough Authority for them (but don't sit at the 500 cap), capture them together + spice tax + a quest → over 30k before the others react. Counters: nuke the capture (irradiated 4 days, T), ceasefire, liberation, assassination forcing village abandonment. Edge cases: a capture finishing after the tax misses it; a nuke dropped late can be beaten by re-entering the capture circle as the capture unwinds (T).
- **CHOAM:** more than 50% of the total shares wins (strictly). Shares come only from the open pool (a buy moves pool -> buyer; a holder's shares never move except by its own sale), the pool is refilled by the spice-report generation (~0.2% of the total per day, total grows) and by the Minor Houses, so every share a rival or we hold is gone from the pool: other holders together holding about half of the total make the win unreachable for everyone, and buying shares ourselves caps a leader's reach without a war (it does not lower its ratio). Winning needs a stake bought late at the final quote: only worth planning with money and open pool. Real players mostly never buy CHOAM for the win outside Harkonnen / Smugglers (Corrino for the buff); 50% of shares wins; Harkonnen and Smugglers are the best at it. 30% is worth holding anyway (data `CMarket_Bonus_2`: +15% army power, +200 max Influence; Corrino also gets its D `CHOAMManipulation` per 1%); 10% gives only Mercenaries and +2 Influence, and shares between the lines return nothing, so a stake that cannot reach 30% stops at 10%. Each tax dilutes shares; a CHOAM leader loses % at every tax unless it keeps buying.
- **Governor (Landsraad):** the weakest condition; Ecaz (Vip immunity + charter lock) and Corrino (base votes) are the threats.

## Economy rules of thumb

- Plascrete is the early bottleneck and nearly worthless late (experts delete plascrete factories late to cut upkeep). Knowledge drives everything; "Lay of the Land" is taken early by every faction that has it.
- Main base buildings outrank harvesters and new villages. The single-slot building's color grants a research bonus to that tree: experts research the tree matching the building they just finished.
- Authority: sitting at the 500 cap wastes income (C1), except while saving for a planned close-out (C13). The Arrakis information field gets agents first (intendant / mentat traits there).
- **Authority sources and sinks (data scan of every `target.resource Authority` attribute, killplan 20261218-091121; income is ~7-10 a day for Atreides and Smugglers, one day = 30 s, so a match yields ~1100 and an Annex costs 120-285):** no Solari / Influence / Manpower / Spice converts into Authority at will. Production: base 4 -> 7.2 a day by g180 (Administrative Hall `Main_AdministrativeHall` +30%); Arrakis field agents (`IField` `productionPerAgent` 1 each, 2 base slots, 3 max, Harkonnen 4; Native Customs adds 20% of that); Military Propaganda (`HighCommand`, trait `TMilitaryPropaganda`, +20% while no faction uses more CP; Atreides snap `aup` 10.11 -> 8.14 at g2520 when the lead went); the **ImperialPropaganda** resolution (type 2, nature 2, target 0: a faction ballot; `Res_ImperialPropaganda` +30% for 20 days to the winner: Smugglers `aup` 7.68 -> 9.98 g600-1200 on 194 votes against 176; ImperialAudit carries the trait id only in `traitId`, `applyResolutionEffects` f@15043 applies `effects.trait`, so it gives its 30 Standing and no Authority); councillors (Paul +2 per allied sietch, Stilgar +1, Ramallo 0.5 per deployed unit, Jamis +70 per liberation; `Faction.pickRandomCouncilors` picks them for an AI); Atreides 10k +2% per positive resolution won; Spacing Guild bribe contract +4% (Spice); first sietch pillage +100 (Monitoring Networks); Fremen only: water <-> Authority in the top bar (`CB_Fremen_FactionBonus5`, `Faction.convertResource` f@3536 from `FlowingResource` closures f30760-62), Heir of Arrakis, Faith. World events (`structure` `worldEvent`, vanilla `AIController.checkWorldEvents` calls `startOrContinueAction` for a paid action): WaterSellerCaravan "Hire them to spread propaganda" 1000 Solari -> 40-60 Authority at once (+60-80 at 500 s for 2000; aiWeight 30, Expansion type only), Ruins "Preserve the ruins" 400 Plascrete -> 30-40 (+60-80; no aiWeight; Fremen "Hide the ruins" is free); the match had one Ruins and one Caravan launch per faction at most (`disc`). Sinks: Annex (20 + distance + owned-village term), each economic treaty 10 now and -10% production (none for Atreides with Jessica), sietch pillage 40, a hero's second recruit 150, Underworld HQ 5 x (n + 1), Peaceful Annexation (the Annex cost + 50 Influence).
- Pillage gives Solari (Harkonnen: intel past 5k). A pillaged village keeps its owner's Crafts Workshop running (decompiled: Devastated halves resource production only, not the workshop's Hegemony, REVERSING "Crafts Workshop reading"), so against a Hegemony leader only an Annex / Liberate of its workshop / special-region villages cuts its passive and its levels; a pillage there blocks our own capture for 20 days. Pillaging a village makes **our own** Annex of it cost +100% Authority for 90 days (D `Pillaged`, pillager only) and makes it untargetable for 20 days (Devastated); exceptions: Harkonnen with Instill Fear (no +100%, and -10% per pillage, stacking to 9: D), Smugglers with Illicit Methods (D `AegisoftheUnderworld`: penalty × 0). A third faction isn't taxed by our pillage, so pillaging a village we want can hand it to a neighbor (C2 edge).
- Running a Solari deficit stops research and can delete buildings (T); Fremen and Ecaz run near it all game.
- **Solari upkeep sizes the army and the buildings** (D `costs.upkeep`, killplan 20261218-112940): a unit costs Solari 2 x its CP upkeep (8 / 4, 6 / 3, elite 20 / 5, harvester 10, hero 20), so the CP cap (40-65) alone costs 80-130 a day against +75 at the start; buildings: Recruitment Office / Crafts Workshop / Plascrete Factory 20-25, Research Hub 16, Airfield / Military Base 12, Missile Battery 10, every main-base building 10; the Command Post cuts army Solari upkeep 30% (`Army_TResUpkeep_MRatio` 0.7). A debt (`SolariDeficit`: Knowledge x0, no mechanical recruit / heal, at -1000 units desert and Village buildings break) costs more than any one building is worth: size army and buildings to net + stock, not to the CP cap, and trim the least useful army when the net stays negative. Built: rules/solcarry.py (AI-POLICY "Solari carry").
- Spice tax: missing it is catastrophic; the exchange rate decides when to sell spice / buy CHOAM. A Spice is worth the CHOAM rate in Solari (1.5-2.5, middle 2: the share not kept is sold at it, the kept share pays the tax); a harvester makes 25 a day, so a Refinery (12 Solari upkeep) is worth about 50 Solari a day and always pays itself (REVERSING "Spice exchange").
- **Solari deficit breaks buildings (D, `trait SolariDeficit`: `TRes_Deficit_Counter` 1000 "Units will desert and Villages' buildings will break until the deficit is resolved"; alert `BuildingDestroyedDeficit` "[building] in [village] has fallen appart because of the Solari deficit"; engine timing unread).** A faction with Solari stock below 0 loses village buildings at random with no demolition row and no enemy near (112940: Smugglers in deficit 3000 of 6900 s, Fremen 3840 s, Harkonnen 660, Atreides 30; rebuilt-without-demolition kinds only in those two: Fremen RecruitmentOffice x3, ResearchHub x2, Smugglers ResearchHub x3, DewCollectors, both Refineries). A Refinery is a village building (400 Plascrete, upkeep 12 Solari + 2 Water, Fremen / Vernius none): when both of Smugglers' Refineries fell (g4091 Shatar, g4181 Hadval; vanilla log `[AIController] null harvester's refinery` at those two instants, `ostat` `ref` 2 -> 1 -> 0, `snap` `spp` 58.6 -> 29.3 -> 0, `structs` still 12) the harvesters stood idle for 900 s until a new Refinery (400 Plascrete = about 8 days of Plascrete income, taken by 50-150 Plascrete picks in between). Spice production is therefore as safe as the Solari stock: keep Solari >= 0.

## Expansion

- **Bunker:** two or three villages close together share turrets (built: bunker score, `turret-steer`).
- **Contact villages** are fought over (built: tension).
- **Specials** (W: each +1000 hegemony when owned, +30 Authority to annex, the only place for Crafts Workshops; value differs per faction, C4). Specials rotate per map; risk depends on the actual spawn, not the region's usual place. W effects: Acid Lakes ground units -10% health/day; Worm Nest military units attract worms 50% faster; Moon Dew Vale (= "Mundu Veil") supply loss -50%, buildings use no water; Desolation +400% supply drain, -40% health/day, -40% speed, unownable; Space Wreck also spawns a wreck discovery periodically:

| Region | Bonus (T) | Best for | Typical risk |
|---|---|---|---|
| White Rift | 2× craft workshop production | all, Corrino most | its owner becomes a target |
| Sandfall | 6% of village upkeep as knowledge | all (put expensive buildings there) | usually backline |
| Worm's Nest | +25% spice; military units attract worms 50% faster (W: hurts any army parked there, attackers most) | all | low |
| Acid Lakes | 2× research hub; units on it lose 10% health/day unless in the owned village | a defensive bunker | hard to retake, also for us |
| Mount Idaho | 2× plascrete factory | early game | – |
| Observatory Mountain | listening post / data center without a neighbor | early intel / influence | – |
| Great Volcano | extra fuel cells; Fremen ceremonial cave 10% | Fremen, Corrino, Vernius | – |
| Polar Sink | water extractor +25 water (not Fremen); supply bubble in the middle | water-hungry (Atreides, Harkonnen), staging point | center: contested by everyone |
| Imperial Basin | 2× recruitment office | Smugglers | center, next to Polar Sink |
| Mundu Veil | -50% supply loss, buildings use no water | Fremen (recycling plant costs 10 water), Smugglers | usually backline |
| Shield Wall | -50% upkeep | low | center |
| Spacing Cruiser Wreck | +1 guild parts | Fremen (start with 0 parts) | – |
| Crescent Ridge | water per wind | Fremen (windtraps), water-short factions | low value |
| Well of Riches | 2× processing plant | low (Corrino with quirks) | – |
| Desolation | uncapturable, -40 health/day, -40% speed | protects a flank; a pathing obstacle | – |

- **Quirks** (2 per village; Investment Office doubles; Corrino up to ×5): best overall Versatile, Ingenious Minds (on spice / rare elements), Hard Workers, Scientists, Scholarly (on specials), Strong Network, Youthful Eagerness, Handymen (early). Building layout per quirk is out of scope (CANDIDATES "Rejected"); a quirk-value term in the Annex score is a possible later item.

## Combat knowledge

- Vetted units win; factions with tanky vetted armies (Atreides, Ecaz) lose a lot when they trade them early. Harkonnen armies are cheap to replace (fast re-recruit) and accept losses.
- Re-recruit while the fight runs, at the rally point nearest the fight.
- Army size is capped by Command Points: base 40, +5 Recruitment Initiative (Military T1; Atreides' Post-Trauma Reintegration), then the Command Post (+10, 1000 Solari + 500 Plascrete, unlocked by that development), +10 Military Propaganda (T3). A full army replaces only what dies: a besieged base cannot heal (it is fighting), so the cap and the free training slots set how fast power comes back, and Solari idles above them. Research the CP developments early (Knowledge only); idle Solari is not fighting power.
- Own turrets / nodes multiply a defender; attacking under enemy turrets needs margin, a flagship to tank, or artillery (built: cover sizing). Under O1 a bunker attack can still be right.
- Kill the airfield first when attacking a region: it cuts reinforcement (tactical, out of scope).
- Worms: walk on rock; thumpers / decoy thumpers lock regions (built: worm reaction).
- Supply does not drain only on ground the game puts in the army owner's `alliedZones` (own and team zones; never neutral or enemy ground; a Peace partner's zone only for Corrino with Imperial Command, attr 456; `Army.isInHostileZone`, also false while harvesting deployed or occupying in range, or with Army_Supply_Protected). Gathering or waiting anywhere else drains.
- Supply numbers (engine `Army.getMaxResStock` / `getSupplyChanges` / `updateSupply`, data constants): max supply = the faction's base + 5 per net Water (Army_Max_Supply_Values 50 / 5, +1 with attribute 982; live fit ~52 + 4.9 x water: 25 water = 175, 50 = 300, 100 = 540, so 25 is enough: players plow far on it, user 2026-12-18); drain 50 per 30 s day (Army_Supply_DailyDrain, x attributes 443 / 454 / 455 deep desert / 461) only off allied ground, also while fighting; refill in an allied supply range (`canSupply`: allied villages / bases / sietches, own or neighbour zone) (0.15 + 0.02 x water) x max supply a day; at 0 supply the army loses its whole life per day (Army_Supply_NoSupplies_MaxHealthDamageRatio 1, same in the deep desert): dead in about a day, not at once; no drain while occupying in range (20), deployed harvesting or with attribute 448; each Annexed village is new refill ground, a Supply Drop +80 a day. The AI's launch check cancels a siege order when the path cost (~0.5 per straight map unit) > 0.7 x the lowest army supply: one hop ~230 units off our land at 175. Water is not a reach lever to buy (AI-POLICY "Reach is not a water target").
- Supply drop keeps an army in the field; running out of supply kills armies (built: supply budget).
- Attacks (user 2026-12-17): gathering and waiting on enemy territory is usually inefficient (supply drains, defenders engage the waiting armies). Players move one big stack (all units) and plow through: Annexing villages on the way (each one extends own, no-drain ground) or pushing straight at the main base.
- Stealth units (Fremen on own land, Smugglers Free Company, Vernius engineers via Satar) need a probe / scan. D: `MProbeSetup` is `aiProhibited` for every AI type and weighted -10, so no AI scans (R1).
- Nuke: D: `NukeTargeting` is aiProhibited for Economy / Military / Statecraft AI types; whether an Expansion-type AI nukes is unchecked.

## Diplomacy and politics

- Truce partners don't fight; breaking a truce (betrayal) costs Landsraad standing (Fremen: a spice-rate penalty instead) and grants a damage bonus.
- Vernius truce = its tech for free: lobbies tend to keep Vernius alive and trused; a faction at war with it loses that (weigh against C7).
- Atreides (Jessica) force truces; Atreides treaties carry no Authority cost, so they are accepted widely.
- Leader containment: whoever leads hegemony by ~3-4k or is about to close is attacked by the others; advancing your own win condition while "helping" breaks lobby trust (human lobbies). C6, O1, O4.
- Near a win (T, usually late, someone above ~20k hegemony) the others truce each other and go for that base. Triggers: CHOAM above ~38% with nobody else near and Solari banked to buy more (several holders near 30%: reaching 50% is no threat); an elected Governor; hegemony very high and rising fast. Between checks they liberate a few of the leader's villages (a base kill isn't always the move; power flips mid-siege). Several factions can near a win at once: the bigger threat now is pulled down, and the ranking changes.
- Commitment (T): a started base attack is finished (one threat less); after a wipe they regroup and return. The truce with another faction breaks only if the kill will be slow and that one is clearly ahead; if the kill is within reach they finish it first. No flip-flopping.
- After a kill (`State.losePlayer`, REVERSING "Elimination"): the dead faction's villages turn neutral and Devastated for 10 days (untargetable, no Peaceful Annex), its other structures and units die, its zones become unowned, its CHOAM shares return to the pool and its Landsraad charters end; it keeps its Influence and its war statuses but plays nothing. The survivors race on among themselves: the leader is re-picked from the factions standing.
- Kill vs keep: killing a faction gives Corrino a third base, Fremen a deep desert, the killer the specials; the others usually stop a base kill by the leader (O5).
- Under a coalition's base kill: a besieged main base should buy the cheapest Non-aggression Pact from the attacker least likely to win (~34 Influence, cheaper the longer the war) before it spends Influence elsewhere; Atreides (Jessica) can force one (~135) and a Diplomatic Congresses win forces peace with everyone. A member leaves only when its own siege is not committed, others keep fighting the leader and the leader is far from winning (AI-POLICY "Own base under a coalition").

## Espionage

- **Cease Fire (Atreides only, 500 Intel + 500 Solari, Landsraad 2):** the zone gets attribute NoFight for 90 s: nothing in it can fight or be attacked, so a main base, its armies and the attackers' armies there are all frozen; a capture gauge pauses. It stops base razing outright (engine: `Entity.canBeAttacked` / `canFight`, REVERSING "Cease Fire"), but it freezes our defenders as well: the use is the time bought (defenders walking in, re-recruiting, the healing), not a fight. Other defensive ops do not stop attackers: Interdiction Zone only blocks airfields and carryalls, Elacca Fog locks combat units, Toxic Vapors only wears armies down (1% life per s, 90 s, every army in the zone).

- Agents: Arrakis field (Authority) first; assassination needs info level 3 on the target + 1 everywhere, infiltration cells, 500 intel + refreshes. Defence: monitoring station + missile turret (kill assassins), counter-intel agents, cell search (searches a region + its neighbours), abandoning villages near the end. Harkonnen sacrificed-agent assassination is undetectable to 50%.
- AI scope: assassination offence is rejected (CANDIDATES); a cell-search response belongs to R1. Edge: a faction with many spread villages (Fremen, Vernius, Ecaz) needs several searches; abandoning a village to survive costs hegemony, which matters under O4.
