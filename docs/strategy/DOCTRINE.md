# Army doctrine: unit mixes per faction, mode and playstyle

What each AI faction recruits (`rules/doctrine.py` reads the tables below at build time: this file is the data).
Gear per mode: [ARMORY-OPS.md](ARMORY-OPS.md) (same modes). Tags as in [GENERAL.md](GENERAL.md) (T transcript, W
wiki / web, D data, C code); web sources: Steam discussions 2022-2025, TheGamer guides 2022-23 (research 2026-10-23;
no curated meta exists, ratios are rare).

## How it works

- **Army purpose.** [The planner](../../tools/rules/doctrine_plan.py) starts in Field. Field uses Early
  before 1,200 game seconds and Late afterward. Both use the same equipment. Defend or recover
  requests Hold. A level-2 base campaign, a direct raze or a Military order at Regroup or later
  against a main base or with Raze requests Siege. Siege takes precedence over Hold.
- **Switching.** The strategic director samples purpose every 10 game seconds. A new request must
  persist for 120 seconds and the current purpose must be at least 600 seconds old. Returning to
  the current purpose cancels the request. A gap over 30 seconds restarts confirmation. Entering
  Siege requires attack evidence refreshed within 20 seconds. An existing Siege tolerates a
  120-second break for regrouping. Purchases only read the committed purpose.
- **Table cells** are relative weights of the faction's recruitable army count. The planner normalizes
  each column to 100 without rounding individual shares. Zero excludes a kind from ordinary recruitment.
  An unlocked, affordable flagship has a separate priority rule. A unit's pick score is how far
  its share is below its weight. Vanilla makes a weighted pick between the two largest deficits.
  The AI usually skips units more than OVER (10) points above their weight to avoid filling every
  CP gap with the cheapest unit. The main base checks cost, unlocks and slots before scoring.
  A short resource wait can reserve room for a stronger recruit.
- **Voluntary upgrades near the CP cap.** The current mix must have at least one whole
  basic infantry unit to spare and need at least one whole higher-tier unit. Only CP may
  block the recruit, and the flagship keeps its Fuel Cell reserve. The AI prefers the
  smallest idle surplus unit that frees enough CP. If it would take two, both must be
  available and the smaller army must still qualify for the second step. The AI releases
  at most one unit per 75 seconds and checks again. Normal recruitment makes the purchase.
- **Styles.** The first recruitment or armory decision picks a style once for the faction using the
  positive relative weights in the headings. The economy gets the same style's Fuel Cell preference.
  Switching purpose changes the column within that style. To add a style, give it a unique name
  and one complete table with nonnegative integer weights. List each unit once, including aliases.
- Unit names are the in-game names (D `texts.name`); the build fails on an unknown name. A variant kind (an upgrade or
  deployment: Torture probe, deployed Mobile Turret, Aramsham conscripts) counts toward its base's share.
  The game data's `baseUnit` takes precedence over an ID prefix. Dying split units
  such as Unchained Cerberus do not count toward the permanent army.
- **Air defense** uses the [armory's threat check](ARMORY-OPS.md) for Field and Hold.
  A unit already in the plan with a counter item gains up to ten points of target
  share, capped at 35. Other shares shrink proportionally. Siege keeps its base mix.
- Shared rules (W): melee holds, ranged works behind it (~1 ranged : 2 melee); demolition units break armor and
  structures; drones / support 1-2 early, CP goes to core units late; fighter ships kill little in the field (they
  force anti-air) but bombers / armor-breakers (Harpy, Hammer) and flagships (they tank base missiles) earn their
  place in Siege; flagships (no CP, Guild Favor) at most one.
- **Variety (user):** a player should meet different army loadouts in different games, but only strong ones: each
  faction has a main style (the meta or the transcript comp) and alternatives built on a documented strength (air,
  drones, artillery, a melee wall); the weights favour the main style. Ships, drones and flagships cost Fuel Cells:
  a style that fields them makes its faction value Fuel Cells in the economy (rules/econ.py, map `dfuel`), so it
  builds Fuel Cell Factories / a Fusion Plant instead of starving its upkeep.
- AI-recruitable since 2026-10-24 (data patch, flag bit 0; vanilla's flags left them out): Support Drone, Artillery
  Drone, Railgun Drone, Spire. Flagships of Fremen / Smugglers / Ecaz (Altar, Wraith, Monument) stay out (other
  recruit rules, unchecked).
- **Siege = cracking a main base (2026-10-25, user: the AI re-gears and re-recruits for this one task):** the mode
  starts confirmation when the faction commits to a base kill (plan level 2, `rules/bkcamp/member.py` sets `dsiege`), so
  the units are bought and geared before the attack. The columns follow the damage per second against a main
  base's armor 10 (D + C, REVERSING 'Damage per hit': armor is subtracted per hit, minimum 1, and never wears
  down; unit debuffs such as the Grenadier's -2 armor or Stinging Gas hit units only): Fedaykin 5.7, Mobile Turret
  4.0 (deployed it hits air only), Warrior 2.5, Infiltrator 1.0, Skirmisher 0.5; Sniper 5.3 (Propelling Ammo
  +30%), Free Company 4.0 (9 with Dismantling Tools), Scavenger 2.5 (5 with Dismantling Tools), Wrecker 0.5;
  Gunner 3.7 (Heavy Loads +8%), Trooper / Executioner 2.5, Cerberus 1.0; HWS 6.0, Ranger 3.5, Warden 3.0, Trooper
  2.0. A trooper / warrior line (20-30%) stays to hold the defenders and soak the base's guns; flagships tank the
  missiles. Corrino prioritizes its first two Incinerators only in confirmed Siege. Other modes
  still recruit Incinerators according to their normal weights.
- **Hero:** not in the tables: rules/army.py chooses it and rebuilds it whenever its recruit check passes (user: a
  strong unit).

## Atreides

#### Style Line (45)
Rangers stack behind troopers early (T, W); wardens anchor late; HWS breach; support drones keep the vets alive (T:
support drones in every comp).

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Trooper | 40 | 20 | 20 | 20 |
| Ranger | 35 | 25 | 25 | 30 |
| Heavy Weapon Squad | 15 | 15 | 40 | 10 |
| Support Drone | 10 | 10 | 5 | 15 |
| Warden | 0 | 30 | 5 | 25 |
| Hawk | 0 | 0 | 0 | 0 |
| Kraken | 0 | 0 | 5 | 0 |

#### Style Gun line (30)
Ranger-heavy (W: "rangers are worth stacking"; a couple of wardens + 5-6 heavy / rangers).

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Trooper | 35 | 20 | 15 | 25 |
| Ranger | 55 | 45 | 30 | 45 |
| Heavy Weapon Squad | 10 | 15 | 45 | 10 |
| Support Drone | 0 | 0 | 0 | 0 |
| Warden | 0 | 20 | 5 | 20 |
| Hawk | 0 | 0 | 0 | 0 |
| Kraken | 0 | 0 | 5 | 0 |

#### Style Air cavalry (25)
W: "a couple of wardens, 3 drone ships and 5-6 heavy / rangers": hawks harass the weakened, the Kraken carries the
wounded and tanks a base's missiles.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Trooper | 40 | 15 | 20 | 20 |
| Ranger | 35 | 25 | 25 | 30 |
| Heavy Weapon Squad | 15 | 15 | 35 | 10 |
| Support Drone | 10 | 10 | 5 | 15 |
| Warden | 0 | 15 | 5 | 20 |
| Hawk | 0 | 20 | 0 | 5 |
| Kraken | 0 | 5 | 10 | 0 |

## Harkonnen

Against a main base, Gunners (`Demo`, 50% AP, 3.67 base DPS / 1.22 DPS/CP) are the primary base-breaker,
backed by Troopers and Executioners as the front line; Harpies have no `Demo` trait (0.50 base DPS) and
serve as AoE defender-clear / execute support rather than direct base-breakers.

#### Style Meat grinder (30)
Numbers, expendable troopers; gunner splash triggers the troopers' berserk; gunners are the anti-armor (W).

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Trooper | 50 | 35 | 30 | 45 |
| Gunner | 35 | 40 | 45 | 35 |
| Cerberus | 15 | 5 | 0 | 0 |
| Combat Probe | 0 | 0 | 0 | 0 |
| Executioner | 0 | 20 | 20 | 20 |
| Harpy | 0 | 0 | 0 | 0 |
| Overlord | 0 | 0 | 5 | 0 |

#### Style Executioner Juggernaut (25)
Heavy Executioner melee cleave core (500 HP, 5 armor, Bloodthirsty) backed by Gunners for armor/base break and an Overlord missile sponge; zero Fuel Cells in field.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Trooper | 55 | 20 | 15 | 30 |
| Gunner | 30 | 25 | 35 | 25 |
| Cerberus | 15 | 5 | 0 | 0 |
| Combat Probe | 0 | 0 | 0 | 0 |
| Executioner | 0 | 50 | 45 | 45 |
| Harpy | 0 | 0 | 0 | 0 |
| Overlord | 0 | 0 | 5 | 0 |

#### Style Harpy Air-Siege (20)
Fuel-Cell air wing: Harpies clear and execute defenders (AoE + 80 HP execute) while Gunners and Executioners crack the base under an Overlord missile sponge.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Trooper | 45 | 20 | 15 | 30 |
| Gunner | 35 | 25 | 35 | 30 |
| Cerberus | 20 | 5 | 0 | 0 |
| Combat Probe | 0 | 0 | 0 | 0 |
| Executioner | 0 | 20 | 20 | 20 |
| Harpy | 0 | 25 | 20 | 20 |
| Overlord | 0 | 5 | 10 | 0 |

#### Style Cerberus Pack (15)
Fast Cerberus flanker/dive core (300 HP, 1.0s attack, infantry debuff) to shred enemy ranged backlines and villages, pivoting to Gunners and Executioners for Siege.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Trooper | 35 | 20 | 20 | 30 |
| Gunner | 25 | 25 | 40 | 30 |
| Cerberus | 40 | 35 | 10 | 20 |
| Combat Probe | 0 | 0 | 0 | 0 |
| Executioner | 0 | 20 | 25 | 20 |
| Harpy | 0 | 0 | 0 | 0 |
| Overlord | 0 | 0 | 5 | 0 |

#### Style Stealth (10)
Probes and Cerberus for annex / pillage / harvester pokes, executioners and gunners late (1-2 probes keeps Fuel Cell upkeep light).

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Trooper | 35 | 20 | 25 | 35 |
| Gunner | 20 | 30 | 40 | 30 |
| Cerberus | 30 | 20 | 5 | 15 |
| Combat Probe | 15 | 10 | 0 | 0 |
| Executioner | 0 | 20 | 25 | 20 |
| Harpy | 0 | 0 | 0 | 0 |
| Overlord | 0 | 0 | 5 | 0 |

## Fremen

#### Style Sietch Host (30)
Balanced combined arms: never mass one type (W: the warrior debuff doesn't stack, infiltrators are fragile, Fedaykin
lose their buff in big stacks); late ≈ 2 Warriors, 4 Mobile Turrets, rest Fedaykin (T); 0 Fuel Cells.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Warrior | 40 | 20 | 25 | 25 |
| Skirmisher | 25 | 10 | 0 | 10 |
| Infiltrator | 20 | 10 | 0 | 5 |
| Mobile Turret | 15 | 30 | 20 | 40 |
| Fedaykin | 0 | 30 | 55 | 20 |
| Spire | 0 | 0 | 0 | 0 |

#### Style Fedaykin Jihad (25)
Elite melee shock core: mass Fedaykin (5.7 base DPS, top Fremen base-breaker) behind a Warrior front line with Mobile
Turret support; 0 Fuel Cells.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Warrior | 50 | 25 | 20 | 30 |
| Skirmisher | 20 | 5 | 0 | 10 |
| Infiltrator | 20 | 10 | 0 | 10 |
| Mobile Turret | 10 | 15 | 15 | 20 |
| Fedaykin | 0 | 45 | 65 | 30 |
| Spire | 0 | 0 | 0 | 0 |

#### Style Shadow Ambush (20)
Stealth Infiltrator + Skirmisher raid comp: dive enemy ranged lines and harass villages (W: mass infiltrators; good vs
sniper comps), pivoting to Fedaykin and Mobile Turrets for Siege; 0 Fuel Cells.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Warrior | 30 | 20 | 25 | 30 |
| Skirmisher | 25 | 20 | 0 | 15 |
| Infiltrator | 40 | 35 | 5 | 25 |
| Mobile Turret | 5 | 10 | 15 | 20 |
| Fedaykin | 0 | 15 | 55 | 10 |
| Spire | 0 | 0 | 0 | 0 |

#### Style Desert Battery (15)
Mobile Turret artillery/AA gunline (4.0 base DPS, deployable AA) screened by Warriors and Fedaykin; 0 Fuel Cells.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Warrior | 40 | 20 | 20 | 25 |
| Skirmisher | 25 | 10 | 0 | 10 |
| Infiltrator | 10 | 5 | 0 | 5 |
| Mobile Turret | 25 | 45 | 40 | 45 |
| Fedaykin | 0 | 20 | 40 | 15 |
| Spire | 0 | 0 | 0 | 0 |

#### Style Desert Sky (10)
Scraps-funded Spire air wing (0 Fuel Cells) over a Mobile Turret and Fedaykin ground core: air the enemy must answer
while Fedaykin crack the base.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Warrior | 40 | 20 | 25 | 25 |
| Skirmisher | 25 | 10 | 0 | 10 |
| Infiltrator | 20 | 5 | 0 | 5 |
| Mobile Turret | 15 | 20 | 15 | 30 |
| Fedaykin | 0 | 25 | 50 | 15 |
| Spire | 0 | 20 | 10 | 15 |

## Smugglers

#### Style Sniper line (35)
Snipers behind scavengers, 1-2 Free Company as the cleanup crew; drones early only (W).

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Scavenger | 40 | 25 | 25 | 35 |
| Wrecker | 10 | 10 | 0 | 10 |
| Sniper | 35 | 45 | 35 | 45 |
| Scavenging Drone | 15 | 0 | 0 | 0 |
| Free Company | 0 | 20 | 40 | 10 |
| Banshee | 0 | 0 | 0 | 0 |

#### Style Wreckers (20)
Wrecker-heavy (user: some players play it): gas spoils supply and breaks armor, scavengers heal on kills; strongest
for pillage cycles and base kills.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Scavenger | 40 | 30 | 35 | 40 |
| Wrecker | 40 | 40 | 10 | 30 |
| Sniper | 10 | 10 | 15 | 20 |
| Scavenging Drone | 10 | 0 | 0 | 0 |
| Free Company | 0 | 20 | 40 | 10 |
| Banshee | 0 | 0 | 0 | 0 |

#### Style Brawlers (15)
Melee comp (T: beats Fremen dives where snipers lose; pairs with Bannerjee).

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Scavenger | 55 | 35 | 40 | 45 |
| Wrecker | 20 | 15 | 0 | 15 |
| Sniper | 15 | 15 | 10 | 25 |
| Scavenging Drone | 10 | 0 | 0 | 0 |
| Free Company | 0 | 35 | 50 | 15 |
| Banshee | 0 | 0 | 0 | 0 |

#### Style Salvage fleet (15)
Scavenging drones loot and fight (500 health, 16 power), stealth Banshees scout and harass, snipers cover.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Scavenger | 40 | 25 | 30 | 35 |
| Wrecker | 10 | 10 | 0 | 10 |
| Sniper | 30 | 30 | 30 | 35 |
| Scavenging Drone | 20 | 15 | 0 | 10 |
| Free Company | 0 | 10 | 30 | 5 |
| Banshee | 0 | 10 | 10 | 5 |

#### Style Scavenger Swarm (15)
Drone-backed infantry swarm: Scavenging Drones sustain Industrial Scavenging (-30% non-mech upkeep aura) through Late and Siege alongside Scavengers, Snipers, and Free Company.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Scavenger | 45 | 30 | 30 | 35 |
| Wrecker | 10 | 5 | 0 | 10 |
| Sniper | 25 | 25 | 20 | 30 |
| Scavenging Drone | 20 | 20 | 15 | 15 |
| Free Company | 0 | 20 | 35 | 10 |
| Banshee | 0 | 0 | 0 | 0 |

## Corrino

#### Style Legion (30)
Balanced combined arms: Conscripts screen, two Incinerators apply burn and Terrifying Mask, Artillery Drones (Long Cannons 96 > 80 base range) and Sardaukar finish.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Conscript Swordsman | 45 | 20 | 10 | 30 |
| Conscript Rifleman | 40 | 20 | 0 | 30 |
| Incinerator | 15 | 15 | 15 | 10 |
| Artillery Drone | 0 | 20 | 40 | 15 |
| Sardaukar | 0 | 25 | 30 | 15 |
| Hammer | 0 | 0 | 0 | 0 |
| Cronos | 0 | 0 | 5 | 0 |

#### Style Bombardment (20)
The heaviest Artillery Drone battery (5.83 base DPS / 1.17 DPS/CP), with a Cronos to soak base fire.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Conscript Swordsman | 45 | 20 | 5 | 25 |
| Conscript Rifleman | 40 | 15 | 0 | 25 |
| Incinerator | 15 | 15 | 15 | 10 |
| Artillery Drone | 0 | 35 | 50 | 25 |
| Sardaukar | 0 | 15 | 25 | 15 |
| Hammer | 0 | 0 | 0 | 0 |
| Cronos | 0 | 0 | 5 | 0 |

#### Style Sardaukar Shock (20)
Zero-Fuel-Cell elite blitz: skips drones in favor of mass Sardaukar (4.67 base DPS, 0 FC, execute) behind Incinerator burn and Conscript screen.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Conscript Swordsman | 50 | 20 | 15 | 30 |
| Conscript Rifleman | 30 | 15 | 0 | 20 |
| Incinerator | 20 | 20 | 15 | 15 |
| Artillery Drone | 0 | 0 | 0 | 0 |
| Sardaukar | 0 | 45 | 65 | 35 |
| Hammer | 0 | 0 | 0 | 0 |
| Cronos | 0 | 0 | 5 | 0 |

#### Style Imperial Fleet (15)
Air-siege doctrine: Hammers (`HeavyDemo`, 4.25 base DPS / 1.06 DPS/CP, -2 armor vs units, worm-immune) plus Cronos (4.50 base DPS, mobile airfield) backed by Drones and Sardaukar.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Conscript Swordsman | 45 | 20 | 10 | 25 |
| Conscript Rifleman | 40 | 15 | 0 | 25 |
| Incinerator | 15 | 10 | 10 | 10 |
| Artillery Drone | 0 | 10 | 20 | 10 |
| Sardaukar | 0 | 15 | 20 | 15 |
| Hammer | 0 | 25 | 30 | 15 |
| Cronos | 0 | 5 | 10 | 0 |

#### Style Pyre (15)
Heavy Incinerator burn core (`Burned_Trait` amplifies all damage taken, incl. bases) with Sardaukar finishers and minimal Fuel Cell load (`dfuel=False`).

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Conscript Swordsman | 40 | 20 | 10 | 25 |
| Conscript Rifleman | 30 | 15 | 0 | 25 |
| Incinerator | 30 | 35 | 25 | 25 |
| Artillery Drone | 0 | 10 | 20 | 10 |
| Sardaukar | 0 | 20 | 40 | 15 |
| Hammer | 0 | 0 | 0 | 0 |
| Cronos | 0 | 0 | 5 | 0 |

## Ecaz

#### Style Court (65)
Squires front, musketeers (also stealth detection) behind, war banners strip armor, knights late (W); musketeers are
weak vs main bases.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Squire | 40 | 25 | 30 | 30 |
| Musketeer | 40 | 35 | 20 | 40 |
| Fencer | 10 | 5 | 5 | 5 |
| War Banner | 10 | 10 | 20 | 10 |
| Knight | 0 | 25 | 25 | 15 |
| Siren | 0 | 0 | 0 | 0 |

#### Style Sky court (35)
W: mechanical ships + knights + musketeers; Sirens are anti-material air.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Squire | 40 | 20 | 20 | 30 |
| Musketeer | 40 | 30 | 20 | 35 |
| Fencer | 10 | 0 | 0 | 5 |
| War Banner | 10 | 10 | 15 | 10 |
| Knight | 0 | 25 | 25 | 15 |
| Siren | 0 | 15 | 20 | 5 |

## Vernius

#### Style Foundry (35)
Suboids early (cheap), meks lock in melee while railgun drones focus-fire, fight-engineers repair (W: rail-heavy;
weak early, machines late).

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Suboid Soldier | 60 | 10 | 10 | 15 |
| Fighting Mek | 20 | 30 | 25 | 35 |
| Railgun Drone | 0 | 20 | 25 | 15 |
| Resonance Drone | 10 | 15 | 15 | 15 |
| Fight-Engineer | 10 | 25 | 20 | 20 |
| Spirit | 0 | 0 | 0 | 0 |
| Folder Relay | 0 | 0 | 5 | 0 |

#### Style Ghost wing (25)
Camouflaged Spirits screen a rail line; Resonance and Folder Relay carry the assault.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Suboid Soldier | 60 | 10 | 10 | 15 |
| Fighting Mek | 20 | 25 | 20 | 30 |
| Railgun Drone | 0 | 25 | 25 | 20 |
| Resonance Drone | 10 | 10 | 10 | 15 |
| Fight-Engineer | 10 | 15 | 15 | 15 |
| Spirit | 0 | 15 | 15 | 5 |
| Folder Relay | 0 | 0 | 5 | 0 |

#### Style Resonance Siege (20)
Heavy Resonance Drones shred armor and clusters behind a Mek front line, Railgun focus-fire, and Fight-Engineers.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Suboid Soldier | 50 | 5 | 5 | 10 |
| Fighting Mek | 20 | 20 | 15 | 25 |
| Railgun Drone | 0 | 25 | 25 | 15 |
| Resonance Drone | 20 | 30 | 30 | 30 |
| Fight-Engineer | 10 | 20 | 20 | 20 |
| Spirit | 0 | 0 | 0 | 0 |
| Folder Relay | 0 | 0 | 5 | 0 |

#### Style Suboid Wave (20)
Early Suboid Soldier swarm floods the board while Meks, Railgun Drones, and Fight-Engineers anchor late fights.

| Unit | Early | Late | Siege | Hold |
|---|---|---|---|---|
| Suboid Soldier | 75 | 35 | 25 | 40 |
| Fighting Mek | 15 | 25 | 25 | 25 |
| Railgun Drone | 0 | 20 | 25 | 15 |
| Resonance Drone | 0 | 5 | 10 | 5 |
| Fight-Engineer | 10 | 15 | 15 | 15 |
| Spirit | 0 | 0 | 0 | 0 |
| Folder Relay | 0 | 0 | 0 | 0 |
