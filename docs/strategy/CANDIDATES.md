# Implementation candidates from expert play

Unbuilt ideas from [GENERAL.md](GENERAL.md) and the faction files. AI-POLICY applies: evidence first. Build one only
after a match log shows the failure in its "Evidence" column; then delete its line here. Each is a bias (weight or ratio
modifier) with exits, never a special case. Items marked R5 need the hegemony / tax reads (REVERSING "Victory readers").

| Id | Idea | Evidence that justifies it |
|---|---|---|
| C1 | At Authority >= 450 (cap 500) `aswap` takes the best affordable Annex at once instead of waiting `ASWAP_WAIT` (`siege.py`). Counts only Authority above a close-out reserve. | `Stocks` rows at 480-500 Authority with no Annex launched for 2+ min |
| C2 | Harkonnen (`InstillFear` blocks the +100% `Pillaged` Annex cost) and Smugglers (`AegisoftheUnderworld` zeroes the penalty) may raid their own top-3 Annex picks; others keep `RAID_KEEP`. A pillaged village is untargetable 20 days (`Devastated`). | their raids skipping next-door villages they later annex at full cost |
| C3 | Atreides cannot pillage neutral villages (wiki; enemy villages and sietches are allowed). Drop neutrals from its raid candidates if vanilla's list doesn't already; the rule's data source is not found yet. | Atreides raid on a neutral village whose order ends `Invalid` |
| C5 | Harkonnen sietch timing: Savage Cleansing (`MonitoringNetworks`) pays +100 Authority the first time each sietch is pillaged; before it, sietch strikes score x0.7; after it, a fresh sietch is worth its Authority at Authority <= 360. | PillageSietch before the tech; Authority overflow after a strike |
| C6 | Leader containment (R5): a hegemony lead >= 3k weights raid / press / hunt scores of every faction at war with the leader; within one tax of 30k its villages get top value, entry ratio relaxes to KEEP, and its back-cap villages become raid targets. | a leader closing out while the others idle or fight each other |
| C7 | Smugglers, Harkonnen, Fremen relax press softness on Corrino / Ecaz / Vernius villages before the target's 5k milestone (needs war status; no war declaring here). | aggressive factions idle in months 1-3 next to a weak at-war neighbor |
| C8 | Corrino, Ecaz, Vernius before their milestone: raids beyond LOCAL need `RAID_FAR` x1.3 force; villages within main-base turret reach score x1.2. | early raids by these factions losing armies far from home |
| C9 | Check `aimod_cover` counts Vernius armed neural nodes (only connected nodes shoot; cutting the chain stops them and the village produces -50%) and the 2 Automated Militia per connected village. | sieges on Vernius villages sized without node fire, then lost |
| C10 | Main-base buildings above village buildings while Solari >= 1000, Plascrete >= 500 and a slot is free (`rules/build.py`; check vanilla's `includeMB` flag). | slots empty with resources banked (add main-base building count to `Stocks` first) |
| C11 | Fremen raid on an at-war village issues Liberate when the force can hold the 6 days (+500 Solari with Freedom Fighters, +70 Authority with Jamis); the freed village is neutral and untargetable 20 days. | Fremen pillages where a safe liberation was affordable |
| C12 | Ecaz raids neutral villages about to become sanctuaries (neutral pillage 500 Solari every 20 days vs sanctuary Tax Collection 300 / 30 days); read eligibility from trait `Ecaz_Eligible_Sanctuary`, not geometry. | sanctuaries made from villages with no pillage before |
| C13 | Close-out spike (R5): when hegemony + next tax + affordable captures >= 30k, reserve Authority and launch those captures together to finish just before the tax; exempt from the spacing gate. | an AI ending within reach of 30k with banked Authority |
| C14 | Faction comfort factor in the one ratio (Vernius x1.25 in a noded zone, Atreides own land, Fremen on sand), capped with terrain. | fight outcomes by location per faction (`fight` rows) |
| C15 | Leader posture (R5): while we lead by >= 3k or are within a tax of 30k, hold a home reserve, raids need the home race at enter x1.3, close-out villages stay unpillaged. | a leading AI losing its lead to a 2-3 faction attack while out raiding |
| C16 | Armory gear: stage 1 data `aiWeights` on each faction's Field-set gear so `checkEquipments` stops picking among zero-score ties; stage 2 wrap the gear score closure (f@41010) for Field / Siege / Hold sets (ARMORY-OPS). | gear per unit kind visibly random in `Stocks`; a siege failing against turrets with Field gear |
| C17 | Our own launcher for ops vanilla has no path for (Orbital Strike, Toxic Vapors, Hidden Thumpers, Hidden Backdoor, Elacca Fog, Epic Quest, Ambient Connection) at their trigger; data `aiWeights` for each faction's priority ops (ARMORY-OPS). | ops held unused for many days; fights lost that a held op would have swung |

Research first: why `tryLaunchOperationFromOrder` always returns False and each op's ability args (C17); what sets a
faction's AI type and councilors (R2); how vanilla offers / accepts truces (R3, peace gate part 2); whether vanilla AI
calls each faction-only ability (`DeployMainBase`, `Sanctify`, `EcazChampion`, `PatentDev`, `BlackoutDev`,
`NetworkNexus`, `RestoreSietch`, `InstallUWHeadquarter`, `Hasten*`; an uncalled one is a gap); how the AI fills militia
slots and re-recruits during fights (R6).

Interactions: C13's reserve is protected from C1 and C2 (a planned capture isn't pillaged inside its recovery window);
C7 / C8 lapse when someone is about to win (C6); pressure on Vernius only while at war (peace buys its tech); a
liberated village is neutral, so prefer liberations where we annex next.

Rejected: unit target priorities and micro (vanilla `unitMicroManagement`), Smugglers synchronized heist, assassination
offence, Landsraad vote tactics, quirk / building layout optimization, nuke timing, Smugglers night attacks, parking a
unit on back-cap villages to block Atreides' Peaceful Annex (raid them instead).
