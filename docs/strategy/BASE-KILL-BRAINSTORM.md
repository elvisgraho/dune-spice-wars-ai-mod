# Base kill: brainstorm and game plans (2026-12-16)

Thinking only. Nothing here is built or tested. It proposes how the AI should kill a main base and names the
premises of the muster / go / raze model that block it. Policy stays in [AI-POLICY.md](../AI-POLICY.md).

Every claim carries a label.

- **[M]** measured. Source follows: `P n` = progress.md line n, `POL n` = AI-POLICY.md line n, `REV n` =
  REVERSING.md line n, `BKP n` = BASEKILL-PLAN.md line n, `L` = my greps of archive
  `work/logs/20261216-102437-*.log` (`bcamp` phase / state / latch rows, `opcast`, `odead`; scan
  `C:\ct\w\bkbrain\od.py`).
- **[D]** game data, read from `work/data.original.cdb`.
- **[H]** my hypothesis or arithmetic. Not seen live.

## 0. The kill equation

A base dies when 40000 hp are shot off it, with no regen and no armor wear [D `MainBase_DailyRegen_Ratio` 0;
M REV 139, 144]. Damage = (armies inside 80) x (hp per army-second) x (seconds they live there). The latest
match delivered about 1,200 hp (3%) [M P 236]. At the measured 1.2-3.3 hp per army-s that is 400-1,000 army-s
of the 13,000 needed [M P 231; division H].

**Rate r (per hit against the base).** Armor is subtracted per hit, after the attacker's multiplier [M REV 144].
So a multiplier on power is worth far more than its face value to a low-power unit.

| Unit (power, cycle) [D] | plain | + Breaches | + Siege Incentives | both |
|---|---|---|---|---|
| Trooper (15, melee 2 s) | 5 | 12 | 7.5 | 18 |
| Flanker / Skirmisher (11) | 1 | 6 | 1.5 | 9 |
| Sniper (21, half armor, 3 s) | 16 | 26 | 24 | 39 |
| Heavy Weapon Squad (23, half armor, 3 s) | 18 | 29 | 27 | 44 |
| Fremen Mobile Turret (30, half armor, range 80) | 25 | 40 | 37.5 | 60 |

Breaches is x1.5 damage received and -3 armor [D `TDefenseSabotage_MainBase`]. Siege Incentives is +50% damage
against main bases [D development `SupportStructures`, Military tier 3]. It multiplies after armor, like
Breaches' x1.5: `Unit.getDamageModifier` adds it to the offense factor of `Entity.getReducedDamage`, which computes
(power - armor) x defense x offense [M REV, corrected 2026-12-16; an earlier draft of this table assumed before
armor and showed 12.5 / 23 for the Trooper]. So it is worth only its face value, and Breaches' -3 armor is what
lifts low-power units. The plain Trooper, Flanker and Sniper values match REV 144 [M].

**Gun G.** The base fires 3 missiles of power 80 per 6 s combo, blast radius 7, ignoring half armor [D
`MainBase_Missiles`, `Main_Demo`]. That is about 230 hp per cycle on whatever stands in the blast, near 39 hp/s
[H: cycle reading]. One 400-500 hp army lasts 10-13 s if the gun stays on it [H]. Defense Sabotage is -30% base
power [D `TGearSabotage_MainBase`], so about 27 hp/s [H]. A village Missile Battery has power 40, range 80 and 4
missiles per cycle [D]. It is worth about 60% of a base gun to anyone inside its range [H].

**Mass N counts by its square.** Against the gun alone, N armies that die one at a time deliver
tau x N(N+1)/2 army-seconds, where tau is one army's life under the gun (450 hp / G) [H].

| Wave against the gun alone [H] | army-s | base damage |
|---|---|---|
| 10 armies, trooper mix (r 2.5 hp/s, G 39) | 630 | 1,600 hp = 4% |
| 20 armies, trooper mix | 2,400 | 6,000 hp = 15% |
| 10 armies with the kit (r 10 hp/s, G 27) | 920 | 9,200 hp = 23% |
| 20 armies with the kit | 3,500 | 35,000 hp = 88%, short of a kill |

The first row matches what goes straight at the base achieved, 3-4% [M P 228]. Two waves of 10 do half the
damage of one wave of 20. The kit rows use r 10, corrected 2026-12-16 from 13 when Siege Incentives was found to
multiply after armor (Trooper 5 -> 18 per hit, 3.6x, not 23). The measured rates say only 1-3 armies were inside 80 at a time, even while latched:
0.40 %/min is 2.7 hp/s, and 1.41 %/min with Breaches is 9.4 hp/s [M P 239-240; division H].

**So a kill needs three things at once.** The **kit** raises r 3.5-4.5x and cuts G by a third. **Mass** means 15-20
armies inside 80 in the same 20 s. A **window** means the defender's army is dead or away, so the gun is the
only killer. The current campaign gates on none of them. It gates on a power ratio, M / D.

## 1. What a strong human does

1. **Breaks the army first, outside the guns.** The user said it for this mod: "wipe or draw off the enemy army
   first, then everyone attacks at the same time" [M BKP 113-115]. The human threatens something the defender
   must answer and fights the relief where no gun reaches [H].
2. **Never fights under two guns.** A battery reaches 80 [D]. Damha sits 70 from Arrakeen, Aegdalus 107, Eydalus
   168 [M P 226]. The human attacks the base on the bearing away from the batteries and leaves those villages
   alone. They fall with the faction [H].
3. **Does not besiege villages on the way in.** A main base has no militia [D `militia: []`; M REV 140]. A
   village siege spawns militia, up to 8 squads [D `Militia_Max_Size`], 3-4 per siege here [M P 227]. Going
   straight at the base creates no new defenders.
4. **Brings units that beat armor 10.** Fedaykin, Snipers, Heavy Weapon Squads and Mobile Turrets do 2-5x a
   Trooper per hit, and Flankers and Grenadiers do 1 [D table above; M REV 144]. The chaff screens. It does not
   hit the wall [H].
5. **Stacks the kit before leaving.** Siege Incentives researched. Breaches (500 Intel + 500 Solari, Landsraad
   level 2) and Defense Sabotage (100 Intel, Arrakis level 1) held, cast as the mass arrives [D `mission`]. A
   Supply Drop on the base zone. If the Landsraad offers Architectural Surveys, the coalition votes it onto the
   leader: x1.5 damage received and half gun power [D `WeakenedStructure`; whom the resolution targets is H].
6. **Assembles by position, not by clock.** Everyone stands 90-110 from the base, just outside the gun, until
   the mass is there. Then all walk in together. The last 30 take 5 s at speed 6 [D `Unit_Speed_BaseWalk`].
7. **Rotates.** The army the gun is on steps out past 80 and the gun picks another. It heals on own land
   (`safeRegen` 0.5 [D], unit unverified) and comes back [H].
8. **Keeps a camp next door.** One owned village 90-170 from the base gives supply, regen and a short walk [H].
9. **Comes back before the defender rebuilds.** Base damage is permanent [D]. A unit takes 3 days to train [D
   `trainingTime`], 90 game s at 30 s per day [day length M P 216, D ability `duration` 3].
10. **Goes early.** D read 0.8-1.05M during the first go and 1.2-1.7M for the rest of the match. The
    coalition's P stayed at 0.9-1.8M from g 830 on [M L state rows, every fourth row sampled].

## 2. Why the current design cannot get there

These are premises of the model. No threshold fixes them.

- **W1. "A go is a fight we enter when we are stronger."** Phases move on M against D [M POL 218]. The whole
  coalition's P was 1.5 x D or more only from g 870 to about g 1340. After that it read 0.6-1.3 x D: three
  factions together equalled one defender at home [M L]. In the four earlier archives M / D never reached 1.5
  in a muster [M P 230]. The one go that did enter above the bar (M / D 1.83 at g 870) took 1% in 345 s [M L].
  So the ratio is rarely met, and meeting it does not kill. A kill has to come from removing D first, from
  striking while D is away, or from a trade that pays in base hp. The gate cannot express any of the three.
- **W2. "Power near the base is damage on the base."** M counts armies within 450 or on the road [M POL 217].
  Damage needs armies alive inside 80 with a siege command. Mn was 0.35-0.7 x M [M P 240], and the rates say
  1-3 armies were on the wall [section 0]. Because mass counts by its square, 0.5 of the wave is 0.25 of the
  damage [H]. No decision in the loop reads the base's damage rate, though the plan asked for it [M BKP
  121-122].
- **W3. "Clear the ground first: field army, then turret village, then the base."** The base is the last rung
  [M POL 237-241]. The wave spent 75% of pass time on a field army, 23% on the village and 2.5% on the base
  [M P 211]. The latch patches the order for one go [M P 217-219]. The premise is still wrong. Under guns, time
  is the scarce thing, and a village siege buys militia for the defender and no base hp [M P 226-227].
- **W4. "One arrival, by walk timers, from each member's own land."** Members leave by (farthest walk - own
  walk) / 6 s [M POL 233]. The first army inside 100 arrived 40-235 s into a go or never [M P 215]. Smugglers
  stood 500-750 out and Harkonnen 750+ [M P 229]. A clock cannot assemble three factions across enemy land.
  A position can.
- **W5. "A campaign is a series of goes."** Three goes filled 780 of 3,020 game s. The gaps were 425 s and
  790 s [M L phase rows]. Each go ends for everyone when the strongest member's M drops [M POL 217], then the
  whole muster repeats. With no regen the kill is cumulative, so what counts is seconds inside 80 per match
  minute. The phase machine is not built to raise that.
- **W6. "Retreat is a fight-balance decision."** At the base the balance is always poor, because D includes
  the gun and the home army. 61 of 74 wave leaves followed our own `retreat` row [M P 245]. Almost all read
  `adj` 0-10 [M P 250-252]. A balance cannot say "this trade is worth it" or "this one army should step out".
- **W7. "Ops, research and unit mix are support."** Nothing in the go waits for them. In the latest match the
  coalition cast Breaches once in three goes. Its members held Defense Sabotage (71 `ophold` rows across the
  three) and never cast it, and they cast no Supply Drop [M L `opcast`, `sdrop`]. The Sabotage cast reads an
  order's phase [M `tools/rules/opsbrain/casting.py` 1208-1220], and the direct raze has no order [M POL 230],
  so it cannot fire there [H]. No rule names Siege Incentives [M grep of `tools/rules`]. Vanilla weights it
  for the Statecraft AI type only [D `aiWeights`]. The plan listed it as to-do [M BKP 77].

**The second go shows W1 to W3 together.** It latched 20 s in and ran 320 s. M read 1.68M at entry (Mn 0.79M
against D 1.42M) and 1.02M at the end. The base stayed at 99% [M L]. Twelve Fremen armies died within 185 of
the base in that go, 9 of them outside 80 [M L `odead`, which logs only armies removed from an order, so it
undercounts]. The wave was beaten outside the guns, piecemeal, and never became a mass on the wall [H].

## 3. Game plans

Each plan can be tried alone. A real kill probably needs A and B together [H].

### Plan A. Kit strike: stack the multipliers, hit only the base

- **Idea.** A go may start only with the kit ready. From the strike commit the single objective is the base.
  Units that do real damage per hit siege it. Units that do 1 per hit screen them against whatever comes out.
  The mass assembles on a ring 90-110 from the base, on the bearing away from batteries, and enters together.
  The go ends on the measured trade, not on M / D.
- **Vanilla gives.** `ArmySiege` on the base, as the direct raze uses now [M POL 241]. The ops and their casts
  (`opsbrain`). The Siege doctrine for units and gear [M POL 247]. A research tree with per-AI-type weights [D].
- **We build.** A "kit ready" input to the go (ops held, Intel banked). A Sabotage cast path for orderless
  armies. A base-only objective with the striker / screen split. A Siege Incentives steer, perhaps as data
  weights only [H]. The assembly ring in place of the 250 strike point and the walk timers [M POL 231-233].
- **Metric.** *Siege rate*: base %/min while a wave army stands inside 80, with mean and peak count of armies
  inside 80. Baselines: 0.40 %/min, and 1.41 %/min with Breaches [M P 239-240].
- **Biggest risk.** The home army, not the gun, is what kills the wave. Then a better kit only makes a short
  visit hit harder. Second risk: Siege Incentives and Landsraad level 2 are out of reach in the time a
  campaign has [H].
- **First experiment (one raze match).** Three switches. Objective = base from the strike commit. The go waits
  for Breaches held, then casts Breaches and Defense Sabotage when the first army is within 250. A testbed lever
  grants the members Siege Incentives at start (whether `scenario.json` can do that is unverified). Read the
  siege rate. It is proven at 3 %/min or more with the kit on. It is dead as the main lever below 2 %/min. Then
  mass is the limit and B moves first.
- **User rules touched.** It removes the field-army and turret-village rungs inside a go (field hysteresis is a
  user rule, POL 239). It waits in enemy land at the ring ("nobody waits in enemy land", POL 233; P 359-360).
  It needs the answer to the open question on held losing fights (P 252-253). It keeps whole-army waves
  (POL 234) and extends "Prepare for the base" (POL 247).

### Plan B. Anvil: break the home army outside the guns, strike in the window

- **Idea.** The go trigger is the defender's army being gone, not our army being big. The coalition makes a
  kill ground outside every gun. That is either the assembly ring itself or a leader village 170-350 out,
  besieged as one pack. The defender comes out and meets all of us without its guns, or stays in and loses the
  village, which becomes the camp. When the defender's army near the base collapses, everyone in reach strikes
  at once with Plan A's kit. A far member such as Harkonnen (750+ out [M P 229]) besieges the leader village
  nearest itself instead of marching. That pins part of the defense and frees it from the synchronizing.
- **Vanilla gives.** Village sieges and the pack capture [M POL 227]. The defender AI's own Defense reaction.
  The battle forecast behind D [M POL 217]. The en-route strike group [M POL 231].
- **We build.** D split into gun and army parts (`Dg`, `Da`). A window trigger on `Da`. A kill-ground picker,
  which is the foothold picker with battery reach excluded. A rule that keeps the pack together at the kill
  ground. The pin role.
- **Metric.** *Strike window*: seconds per match with `Da` under a third of our power within 250, and base %
  lost inside those windows against outside.
- **Biggest risk.** The defender turtles and never comes out, or rebuilds in under 90 s so windows are too
  short. D rose all match even though the coalition fought it [M L].
- **First experiment (one raze match, no behavior change).** Log `Dg` / `Da` and the leader's army count within
  450 of the base on `state` rows, and a `window` row when `Da` stays under half its running median for 60 s.
  The same question can be put to the four existing archives: while Eydalus was besieged for 190-600 s
  [M P 226], did the leader's armies leave the base? Proven if a match shows one window of 90 s or more, or the
  leader's army walks out to a besieged village. Dead if `Da` never dips while villages 107-168 out are under
  siege. Then only a pin by a second member can open a window.
- **User rules touched.** "Never assume three AIs" (POL 217): the pin role must be optional, and a lone member
  falls back to Plan A. It implements the user's own sentence in BKP 113-115.

### Plan C. Forward camp: a standing siege with rotation

- **Idea.** Stop running goes. Take one village 90-170 from the base once and hold it as the camp. Armies cycle
  one by one. In, hit the base, step out when the gun turns on them or life falls under a bar, heal at the
  camp, return. Reinforcements walk to the camp, not to a muster at home. The campaign state is "camp held,
  siege on" plus one small state per army.
- **Vanilla gives.** Supply and regen on owned land [D `safeRegen`]. Per-army Move and life reads. The foothold
  capture [M POL 226-229]. The fight-micro hook [M P 82-86].
- **We build.** A per-army rotation controller at micro cadence. The campaign pass is 5 s [M POL 215] and the
  gun kills in 10-13 s [H]. A per-army state in place of the shared phase. A retreat exemption that leaves
  temporary armies to vanilla [M P 356].
- **Metric.** *Duty cycle*: army-seconds inside 80 per match minute, and armies lost per 1% of base.
- **Biggest risk.** The gun follows its target the 13 s it takes to walk out, so rotation saves nobody [H]. Or
  the defender retakes the camp. It is the largest build and it rewrites the phase machine.
- **First experiment (one raze match).** One switch. A wave army inside 100 of the base below 40% life walks to
  the strike point. Log `rot` rows: out, alive at 100, back inside. Proven if 60% of exits survive and return
  within 120 s. Dead under 40%.
- **User rules touched.** Whole-army waves (POL 234) would have to mean "the whole army is committed, units
  rotate". Camp before go changes the foothold order. It fits "keep expanding toward the base" (POL 228).

### Not plans

- **Out-ranging the gun.** Of these four factions only the Fremen Mobile Turret reaches 80, which equals the
  gun [D]. Corrino's Artillery Drone with Long Cannons would reach 96 [D, ARMORY-OPS]. Corrino only.
- **Nukes.** `NukeTargeting` is disabled in the data [D].
- **A higher entry bar** and **a wider retreat window** are already ruled out [M P 230, 251-252].

## 4. Recommendation

1. **Instrument first, in the same build as the first experiment.** One row per pass during a go: the base's
   raw life, armies inside 80 per member, and `Dg` / `Da`. Today the hit time per army and base life under 1%
   cannot be measured [M P 243]. Without it every match ends in a reading of 97-99% that says nothing.
2. **Plan A first.** It is the cheapest, it uses hooks that exist, and the arithmetic says nothing kills
   without it. A trooper wave of 20 against an undefended base still does only 15% [H]. Every other plan ends
   with armies on the wall, so the kit pays in all of them.
3. **Plan B's shadow log in the same match, then its trigger.** It is the only answer to the second go (latched,
   320 s, base unchanged) and it is the design the user asked for.
4. **Plan C last.** Try only its exit-on-life switch early, because that one result decides the plan.

**Target to judge all of them by.** Armies lost per 1% of base. A kill that costs one coalition army set
needs about 0.3 [H].

**Stop doing.**

- Tuning BC_KILL, BC_POT, BC_KEEP and the near M (BC_M_R). The ratio they bar cannot open a kill (W1).
- Besieging turret villages inside a go. Keep a village only as a one-time camp.
- Tuning the latch radius and razecheck's latch share. The latch repairs a ladder that should go.
- Tuning the retreat window. It changes about 2 retreats a match [M P 251-252].
- Synchronizing by walk timers.
- Casting Breaches into a go that has no mass, and starting a go that has no kit.
- Grading a match by its final base percent.

**Decisions only the user can make.**

- May a go drop the field-army rung and fight a field army only when it attacks the strikers?
- May the wave wait 90-110 from the base in enemy land, on a Supply Drop or beside a camp?
- Should a losing fight at the base be held while the trade (base hp per army lost) is good?
- May a far member pin a village instead of joining the wave?
- May Intel, agents and research be reserved for the kit once the plan reaches level 2?
