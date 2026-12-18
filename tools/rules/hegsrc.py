"""The leader's Hegemony sources a plan member can reach (docs/AI-POLICY.md "Hegemony sources of the leader").

A Hegemony leader at LATE_HEG (20000) is within the 30000 that ends the game; what it still needs comes from a few sources: its taxes
(a rate), the villages it captures next (hegfinish's three public slots `vhu*p`, a special one +1000, a plain one +600 / 800), and nothing
else a member can touch before it lands. The members' tools on a slot village are, cheapest first: Annex it (1.5 d on the spot; the
village turns ours, which a Peaceful Annexation cannot take), Pillage it (0.5 d; Devastated 20 days = the rest of the match, and
Devastated aborts a Peaceful Annexation that is running, with a full refund: GENERAL / Atreides "Peaceful Annexation"), occupy it
(blocks the Peaceful Annexation too). Every one of them starts with the village in vanilla's `getSiegeableVillages` list, which keeps
only villages `isInSupplyRange` of the picker's own land (REVERSING): killplan 100309 `vheg pu1` 803 (Marnit, 170 from the Atreides
village Yanit, 1000+ from every member) was no candidate of any member's Annex (`acand`) or raid scan for 170 game days, the
Peaceful Annexation started g2934 and the win came g3089.

`source_reach` is the one test: the strat.py `isInSupplyRange` wrapper calls it during a member's own Annex scan (`ascan`) or raid's
Pillage scan (`rscan`) and answers yes for a village of the plan leader's counted public slots while that leader holds
HS_HEG. It reads the leader's own slot list only (never another faction's private plan) and only for a member at level >= 1 (at
war with the leader); the walk, the supply budget, the force test and the Annex cost stay with raid.py / the Annex picker, which still
judge the trip. Spare armies only (`_launch_ready` keeps the live campaign's), so the base kill loses none: this rule adds
candidates, it removes none and gates none.

`leader_near` is the same Hegemony test for the ranking (raidlaunch.py: a source of a leader at HS_HEG outranks every other village).
Fails safe: a missing map, leader or slot is `no` (vanilla's own answer)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.armyclaims import _bk_target

HS_HEG = bks.LATE_HEG   # the leader's Hegemony from which its sources are contested every tick (the win is 30000; user: nothing done between 20k and 30k "screwed up")
HS_RAID_W = 0.02        # raid ranking weight of a counted slot of a leader at HS_HEG (CAP_RAID_W 0.5 below it): it outranks any other candidate. A guess


def leader_near(fb, b, cx, ld, no):
    """Fall through when faction register `ld` holds at least HS_HEG Hegemony; else jump to `no`."""
    hv = b.call('ent.Faction.getResource', ld, b.const('i32', 7))
    fb.op('JSLt', a=hv, b=b.const('f64', HS_HEG), offset=no)


def source_reach(fb, b, cx, owner, ve, no):
    """In a getSiegeableVillages scan of `owner` (map `rscan` set, or `ascan` == now): fall through when entity register `ve` is one of
    the counted public slots of owner's plan leader (level >= 1) and that leader holds HS_HEG; else jump to `no`."""
    from rules.capcontest import _forecast_capture  # lazy: capcontest star-imports the chain that imports strat
    scan = _uid('hsc')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rscan'), fb.dyn(owner)), offset=scan)
    av = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'ascan'), fb.dyn(owner))
    fb.op('JNull', reg=av, offset=no)
    aq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=aq, src=av)
    fb.op('JNotEq', a=aq, b=b.field(_state(fb, b, cx), 'time'), offset=no)
    fb.label(scan)
    ld = _bk_target(fb, b, cx, owner, no)
    leader_near(fb, b, cx, ld, no)
    _forecast_capture(fb, b, cx, ld, ve, no, False)
