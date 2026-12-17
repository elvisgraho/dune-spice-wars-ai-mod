# Keeping a decisive attack together

Proposal, 17 December 2026. Source reviewed through `4dfbef2`. No gameplay changes in this document.

**Keep the army together from departure through contact.** A village rebellion can cost us a village.
It should never cancel a committed attack or peel a unit out of it. Send the smallest sufficient local
response from spare troops or new recruits if it can arrive in time. Otherwise accept the damage,
remember the recovery opportunity and keep attacking. A late game alone is no reason to group every unit.

## What happened

The strongest evidence is the archived killplan match `20261217-203635-962efa3e-bcb0e33b24.log`
in `work/logs`, build `4c3f656`. Times below are game seconds. This is a boosted scenario, not a win-rate estimate.

- Coordinated departures already work sometimes. Two strikes took Arrakeen from roughly 100% to 76%
  to 48%. The second committed 558k power from two factions at g2230. Two later attempts aborted.
  Atreides won on hegemony. Treat time until the next effective attack as part of the cost of the first.
- At g2850 the campaign pulled ten Fremen units off a neutral foothold Annex at Tuo-Al'mah.
  At g2895 eleven Fremen got successful campaign moves. Ten headed to the same intermediate waypoint
  near Ulval. At g2935 only one was ready on the assembly point, with 104,544 power against a coalition
  minimum of 186,932. That is a snapshot, not a count of everyone who ever arrived. By g2965 ten of
  those eleven had at least one `skip refill`. The gate covers health and projected supply. A movement
  order alone says little about what force will be usable at contact.
- The proposed Ulval liberation was **refused** at g2933 (`sfc` 79, `space why fc`, no corresponding
  order). There was still a tactical diversion. Fremen elite 33416 got a successful move toward
  (620, 886) at g2940. At g2944 its `ArmyFight` targeted militia 40372 about 180 units away.
  At g2944, g2950 and g2969 its distance from Arrakeen was about 130, 163 and 253 respectively.
  It first logged `skip refill` at g2950. The diversion started before that refusal. This was enemy
  militia, not a confirmed recall to handle a domestic rebellion.
- Focus already occurs. At g2259 seven Harkonnen units received attack calls on trooper 2285.
  It moved from 26 to about 73 units from Arrakeen by g2275, when `wchase` suppressed further calls.
  At g1580 four Fremen units each got a successful base siege and then a successful attack on the
  same enemy elite on the very same tick. Fighting that elite may have been right. The two writers
  made the choice independently.

I checked seven archives for the same unit's `ArmyFight` calls within 30 game seconds after a
successful campaign `ArmySiege` on Arrakeen. Counting unique faction/unit pairs with any such target
more than 70 map units from the base, out of all pairs sent successfully to siege it, gives
9/19 (134810), 4/16 (173548), 7/21 (182854), 19/22 (190306), no eligible sends (194621),
1/7 (201717) and 0/26 (203635). Distances use logged coordinates. These are calls, not confirmed hits
or time spent chasing. The builds and battles differ. Keep the existing wave guard while investigating
the approach. A tighter universal radius has little support here.

**Already addressed separately.** [Current work](../progress.md) records `919b243` protecting nearby
neutral footholds and follow-up work on route costs and recovery paths. The cited match predates that
fix. Recheck on the merged build. A better target selector cannot fix a march the stack cannot supply.

## Implementation order

### 1. Protect actual marchers and leave the rest available

Built: march membership (`bkstate.march_member` / `march_admit` / `march_release`, `bkcamp/shared.py` `_march_admit` / `_march_sweep` / `_claim_member`, go.py approach, raze.py wave, `armyclaims._claimed` / `_rallying`); see AI-POLICY "March membership" (commit on branch `worktree-agent-af7e7580ea6ddf27a`). Own-base call: marchers that cannot get home before the observed time to fall stay on the attack (`bkstate.home_late`). Not built: the recruit response to a rebellion (vanilla recruits; nothing to command).

### 2. Make the march and the fight agree

Built: `rules/leave.py` (`aimod_leave`), strike / micro / raze call sites and `go.py` arrival by progress; see AI-POLICY "Base-kill campaign", "Contact on the march".

### 3. Focus on the next useful kill

Give each local group on the same mission one primary target across zone boundaries. Keep unrelated
fights independent. Use only visible, attackable enemies the participating units can actually hit.
Estimate time to remove each threat from remaining effective health, time to first hit and damage from
units that can connect. Prefer the quick kill that removes the most dangerous incoming damage. Use
observed health loss when damage estimates are unreliable. Stay on a productive focus unless the
target becomes invalid, escapes or a materially better threat emerges.

At the base, compare continuing siege with killing the blocker first. If the base will fall before
the defender matters, finish it. Otherwise concentrate enough attackers to secure the kill quickly.
Leave units that cannot connect in time, excess damage and effective siege specialists on the base.
When the defender retreats, take a finishing hit already in reach if worthwhile. Resume siege as soon
as chasing would cost progress. Reconsider a returning enemy that is again dealing damage. Keep the
capture leash and necessary occupiers intact at villages.

### 4. Extend only after the base case works

For a decisive late-game village capture or field battle, compare the concentrated attack against
continuing separate jobs. Group the available force when it changes the likely winner before relief
or a victory deadline. Let the existing order own that group until the contest is settled, then release
surplus units. Keep small raids, easy expansion, rebel cleanup and routine defense on current sizing.
No permanent reserve percentage, global late-game switch or LLM dependency.

## How to judge the changes

Compare one change at a time against the same merged baseline, scenario and seeds. Log transitions by
go, army and objective, including accepted departure, diversion reason, first actual hit, target exit,
return to objective, loss and release. Separate command attempts from accepted actions and damage.

- In killplan, compare power arriving together, base damage per attempt **including aborted attempts**,
  time to the next damaging attack, base kills before the rival wins and attacker losses. Check for
  a runner, a real blocking army, a nearly dead base, a split caused by a worm and an absent partner.
- In ordinary-resource games, check village losses, time to clear rebels with spare troops, expansion,
  veteran losses, home-base survival and wins. Include a human who deliberately baits pursuit. A faster
  first kill that costs the base race is a regression. Missing encounters are inconclusive.
- Limit offline checks to ownership, stale-state cleanup, invalid targets, rejection handling and both
  boot builds. Do not freeze target rankings, stack sizes, decision timings or a preferred tactic in tests.
