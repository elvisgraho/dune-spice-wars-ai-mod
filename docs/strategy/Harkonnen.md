# Harkonnen

Tags as in [GENERAL.md](GENERAL.md) (T transcript, W wiki, D data, C code). Candidates: [CANDIDATES.md](CANDIDATES.md); overrides O1-O5: GENERAL "Core principle". Shared rules: GENERAL "Shared rules".

## Identity (T)
B tier. **Pillage machine with a cheap, fast-replaced army.** Wins by CHOAM (with Smugglers, the best) or a late hegemony spike from instill-feared villages. Weak at passive hegemony (crafts come from Symbols of Authority, which only unlocks the Crafts Workshop and gives +1 Authority per oppressed special region; with no special village there is no passive source at all, so special-region Annexes and a workshop on each are the whole of it; an obfuscated crafts tech doesn't hit it). Knowledge-hungry (30-40 by month 5). Central villages make it easy to 3v1.

## Reference (W unless tagged)
**Faction:** Oppression on own villages (+100% production; afterwards -20% local production and a daily chance to rebel); sacrifice an agent to cut a mission's cost and preparation; villages +5% production per active militia; villages -10% production base. **5k:** +50 intel per village pillaged; a free Brainwashed agent after killing 20 non-mech enemy units. **10k:** sacrificed agents may not consume the operation; +1 agent slot in each non-faction field.

**Sacrifice:** the agent dies; -30% Solari and intel cost, -100% preparation time, undetectable, no capture. **Rebellion:** rebels occupy the village, -100% production, buildings disabled until the rebels die (sources: oppression, Fremen Awaken the People, Mother Ramallo, Authority deficit).

**Councillors**
- Cron Vatia triples construction speed in oppressed villages, refunds 2 Manpower per empty slot and pays 50 Solari per rebel killed.
- Umman Kudu adds 2 Manpower, cuts recruitment time by 30% and grants 1 armor in regions with an active Harkonnen operation.
- Feyd-Rautha grants 20% more Influence and doubles agent recruitment while at least one village is oppressed. Corruption costs the elected enemy 30 standing. Harkonnen is immune.
- Piter De Vries pays 60 Solari per current agent on sacrifice. Each sacrifice multiplies future costs of **that mission** by 0.85. [Intel budgeting](../../tools/rules/factions/harkonnen/intel.py) counts sacrifices by mission ID.

**Heroes:** Glossu Rabban (+1 heavy militia per village; uncontrollable units near him become Thralls: +20% damage, +1 armor, +20% speed, and buff him; Gladiator Drugs toggles nearby non-mech units uncontrollable) · Iakin Nefud (steals an ally's health instead of dying; Bloodthirsty per nearby death, ×20: +1 power, +0.5 armor; Cannon Fodder: nearby level-1 units lose upkeep / CP, refund 50% on death, can't regenerate).

**Units:** Trooper (rank and file), Gunner (explosives, stun), Cerberus (fanatic, stealthy splitting fodder, T), Combat Probe (light air, concealed), Executioner (heavy armor, regenerating shields; bloodthirst stacks revive it, T), Harpy (air, area missiles), Overlord (frigate with drone-ships; decimation protocol, T).

**Developments:** Work Ethics (+5 plascrete, +3 manpower; Maintenance Center) · Martial Economy (+1 militia slot; Office of Order) · Arrakis Butchers (+10 water; +50% damage vs militia / rebels; +5 manpower per militia / rebel killed) · Assembly Lines (Combat Probe / Harpy -30% cost and time) · Adrenaline Addiction (+10 CP; +1% attack speed per nearby death, ×50; 2nd gear slot) · Cruel Reputation (operations on a faction in conflict refund 25% of their Solari as Influence) · Landsraad Whispers (+2 intel per Landsraad agent, +1 slot; Landsraad Quarters) · Enhanced Questioning (+1 intel per oppressed village; Interrogation Center) · **Instill Fear** (D: each pillage adds a stack of -10% Annex Authority for that village, up to 9 stacks, and pillage doesn't apply the +100% `Pillaged` cost; -50% Annex cost on villages Harkonnen owned before) · **Savage Cleansing** (D id `MonitoringNetworks`: +100 Authority the first time a sietch is pillaged and reveals another sietch; a successful pillage resupplies 25% of max supply in the circle) · Symbols of Authority (+1 Authority per oppressed special; Crafts Workshop).

**Buildings:** Office of Order (D `OppressionHeadquarter`: oppresses continuously for free; militia fight rebellions) · Interrogation Center (+10 intel per enemy unit killed; captured agents always brainwashed).

**Operations:** Combat Drugs (100 intel, CHOAM 1: non-mech allies -10% health/day, +10% speed, +30% damage) · Sleeper Agent (200/200, Arrakis 2: dying non-temporary non-mech units spawn a sleeper agent 50% of the time; D aiWeight Military 10) · Toxic Vapors (500/500, Guild 2: non-mech units lose 30% health/day, no regeneration). **Loadout (T):** Sleeper Agent + Combat Drugs.

## Expert play (T)
- Pillage routes from minute 1; mark villages to take later and keep pillaging them (cost falls, D-confirmed); save sietch pillages (Authority) for the Authority spike; capture 4-7 feared villages at once before a tax.
- Fill militia in every village (+5% production each, W); Office of Order on spice fields and specials (its upkeep is high).
- Fight: Cerberus run in, executioners stack, Sleeper Agent + Combat Drugs + Toxic Vapors on the fight; re-recruit faster than the enemy (Kudu).
- Two pillage groups minimum; keep the pillage cycles in sync so villages come off cooldown together.

## Matchups (T)
Strong vs Smugglers, Ecaz, Fremen, Vernius in the open. Corrino is the hard counter (Sardaukar execute executioners): more gunners / troopers, vapors, bait orbitals.

## For our AI
**As Harkonnen (defaults):**
- [Unit mixes by goal](DOCTRINE.md#harkonnen) and [armory sets](ARMORY-OPS.md#harkonnen)
  are editable tables. Field Cerberus takes Stealth Gear first. Against aircraft,
  Gunners favor Bird Slayer. Base assaults keep Heavy Loads and target 30–35% Gunners.
- [Instill Fear](../../tools/rules/factions/harkonnen/raidfear.py) can prepare the next neutral capture when saving Authority takes at least 24 days. The estimate includes travel and combat before the 20-day Devastated lock. Each stack cuts the base Authority cost by 10% for any later annexer, up to nine stacks. Nearby special regions stay protected.
- [Manpower production](../../tools/rules/factions/harkonnen/economy.py) supports both recruitment and Oppression. Favor Offices of Order on Spice and special regions. Each costs 6 Manpower per day. Leave at least 6 per day after upkeep, or 18 while saving up to 75. With 12+ free CP and less than 75 Manpower, put new Offices of Order on hold. If income also falls below 18, prioritize extra Recruitment Offices to support the rebuild.
- [Manual Oppression](../../tools/rules/factions/harkonnen/oppress.py) costs 20 Manpower. Keep a replacement infantry unit affordable when there is room for one, and wait for 75 Manpower during a larger rebuild.
- [Combat Drugs and Sleeper Agents](../../tools/rules/factions/harkonnen/operations.py) check who is in the affected zone. Drugs needs two infantry in a field fight or three near an enemy base. At a sietch or renegade base, save it for infantry still fighting a substantial garrison with a 1.2–2.0 power advantage.
- [Toxic Vapors](../../tools/rules/factions/harkonnen/vapors.py) weighs expected enemy losses against losses to our own troops, allies and neutrals.
- Savage Cleansing rewards the first pillage of each sietch with 100 Authority (C5).
- Fights near own land / with own ops count stronger (C14), since its units are cheap to replace; the one retreat measure stays.
- Pressure weak-early neighbors (`pressmode.py`/`oppcost.py`/`vproact.py`; stepping-stone gaps in C7) and stay in the CHOAM race (`choam.py`, `chbudget.py`).

**Overrides / edge cases:**
- Before Instill Fear, pillaging a future capture doubles its cost for 90 days (D `Pillaged`): `factions/harkonnen/raidfear.py` checks the development, not the faction name.
- A pillaged village is untargetable for 20 days (D `Devastated`): close-out timing must leave the village free at capture time.
- Rebellions from oppression are expected: vanilla Defense handles rebels; an at-war army at the same village still triggers the rally (built).
- Against Corrino the comfort factor stays neutral.

**Against Harkonnen:**
- Toxic Vapors: -30% health/day for non-mech units in the region; prefer waiting it out unless O1 / O2.
- Its feared backline is its close-out. Our pillage of one makes it untargetable for 20 days (D `Devastated`), which delays a Harkonnen capture right before a tax; taking the village removes it. The fear stacks sit on the village (D trait); whether they survive an owner change is *unverified*.
- Expect sacrifice-launched ops (undetectable) and assassination attempts.

**Already covered:** Instill Fear raid scoring (`factions/harkonnen/raidfear.py`), oppression (`factions/harkonnen/oppress.py`), mission priorities (`opsbrain/loadouts.py`), research progression (`factions/research.py`), CHOAM budgeting (`chbudget.py`), ship/frigate AI (`shipbrain/`), rebels vs rally (`rally standoff / raiders`), `dstop`, `raidlaunch.py`.
