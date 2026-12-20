"""Supply Drop wanted for a payable Annex that no army reaches (AI-POLICY "Supply Drop for an Annex out of supply reach").

Where it runs: `annex/scoring.py`, at the supply-reach drop, for each Annex candidate no army of ours reaches (`vsupd` false for
every army). A faction without the Peaceful Annexation (every one but Atreides) has nothing else that takes such a village:
the ability is the only Authority sink that needs no army (data `PeacefullyAnnex` `onlyForFactions` Atreides; every other
Authority cost is a treaty, a sietch pillage or an Annex). When the Annex cost is covered by the stock the village is Authority
banked behind supply, and a free Supply Drop (map `sdfree`, rules/sdrop.py) is what lifts the walk: `aimod_vsupd` credits it,
`sdrop-trip` lifts the engine's read to supply - SUP_RESERVE. The faction then needs the operation in its kit, which its
loadout ranks fifth (Harkonnen: after Sleeper Agents, Combat Drugs, Scavenger Team, Decoy Thumper). The stamp (map `sdwant`
faction -> time) is read by `opsbrain/loadouts.py ops_scores`, which ranks MSupplyDrop first while it is fresh."""
from rules.common import *  # noqa: F401,F403
from rules.pannexpolicy import _pannex_holder


def emit_drop_want(fb, b, cx, helpers, rke):
    """Emitted at the drop of Entity register `rke` (an Annex candidate no army reaches; faction = reg 1, siege action kind =
    reg 2): stamp map `sdwant` for a faction that cannot Peaceful-Annex it when its Authority covers the Annex cost."""
    u = _uid('sdw')
    g = fb.try_()
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset=u + 'x')
    _pannex_holder(fb, b, cx, 1, u + 'h')  # jumps to `h` unless the faction holds the ability (its own fallback follows)
    fb.op('JAlways', offset=u + 'x')
    fb.label(u + 'h')
    st = b.as_a(rke, 'ent.Structure', u + 'x')
    fb.op('JNull', reg=st, offset=u + 'x')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', 1, b.const('i32', RES_AUTHORITY)), b=_annex_cost(fb, b, cx, st, 1),
          offset=u + 'x')  # the Authority is not there yet: the hold waits for it, a drop would only sit
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'sdwant'), fb.dyn(1), fb.dyn(b.field(_state(fb, b, cx), 'time')))
    fb.label(u + 'x')
    fb.end_try(g)
