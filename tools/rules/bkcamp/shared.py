"""Base-kill campaign: what more than one section uses: the refill gate, arrival projection, and campaign-local
constants (docs/AI-POLICY.md, base-kill campaign). Emitter context (`_take` / `_give`) lives in `rules.common`;
shared campaign thresholds (`BC_DR_AT`, `BC_FF_GO_T`, ...) live in `rules.thresholds`."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _claimed, _emerg_held
from rules import bkstate as bks
from rules.commands import _do_on, _move_to, _take_army  # noqa: F401  re-exported via star import (vstrike.py)
from rules.tasks import _release_owner
from rules.micro import flee_owned
from rules.travel import SHUTTLE_MAXD, SHUTTLE_MIN


def __getattr__(name):
    """`from rules.bkcamp.shared import *` reads `__all__` here, after the whole body ran: every name (underscore
    helpers too) is exported wherever it sits. Never write a hand-placed `__all__` list."""
    if name == '__all__':
        return [n for n in globals() if not n.startswith('__')]
    raise AttributeError(name)


ATB_TRUCE_NODRAIN = 456  # Army_Supply_NoDrain_TruceRegion (Corrino's Imperial Command): no drain in a Peace partner's zone
BC_T = 5             # s between campaign passes per faction (under CLAIM_TTL: the muster claims hold)
BC_MUSTER_R = 450    # coalition armies this close to the leader's base are mustered (900 held nearly the whole
                     # coalition on a mid-size map: M = P in every row, match 2026-10-24 14:20)
BC_GO_WIN = 60       # s: a member launches within this of the go time (once per go)
BC_STAGE_AT = 150    # an army this close to its staging structure has mustered
BC_MOVE_T = 20       # s: an army is sent to the staging structure at most this often
BC_CLAIM_KEEP = 20   # s: an army the campaign claimed this recently stays in it wherever it walks
BC_DR_T = 2          # direct raze: re-sent this often while idle within BC_DR_AT (an idle army: at once)
BC_DR_BUSY_T = 20    # ... and this often while it has an action running (its ArmySiege walk: not restarted)
BC_DEP_SUP = 0.5     # muster / direct raze before its wave left: below this supply share or BC_DEP_LIFE life an army
BC_DEP_LIFE = 0.51  # isn't taken (vanilla resupplies it first; > 0.50 so a 0-supply army at dist 0 still refills under BC_ARR_FIGHT_S = 15)
BC_VAN_SUP = 0.9     # AI_UnitSupply_LowValue (data): vanilla sends an idle army under this supply share to resupply; at or above it none does
BC_ARR_FIGHT_S = 15  # s of ring fight the arrival projection charges in supply (relaxed from 30 so full stacks reach ~400-550u)
BC_ARR_LIFE_DMG = 0.4  # ... and the life an army must keep at its end when the base is damaged (below BC_DMG_LIFE): finished by what arrives (a guess)
BC_DMG_LIFE = 0.6    # a base below this life share is a damaged one (no regen, REVERSING 'Main-base Raze'; a guess, killplan 590cda3d: hp 29 waited 555 s for a kit): the go waits for no kit
                     # (phase.py kit_gate) and its arrival gate asks only the starving floor of an army on our land (`_arrive_gate`): the mass a kill needs shrinks with sqrt(life)
BC_KS_AT = 45        # go.py's ring: an army this close to the ring point is on the ring (ready, and stays); here for the route length's end
BC_ARR_RING = 130    # the assembly ring's radius from the base (go.py BC_KS_RING): the march's supply projection ends there. Gun range 80 + the on-point
                     # tolerance BC_KS_AT 45 + 5: an army 'on the ring' stands up to BC_KS_AT nearer the base than its point and must still be outside the guns
                     # (was 100: killplan 20261217-221611, 26 `in80` rows before the strike, every one at 55-79 from the base, the ring point at 100)
BC_DROP_IN = 60      # legacy constant kept for reference (drop credit now keeps rr = BC_ARR_RING and adds SD_DROP_BONUS)
SD_DROP_BONUS = 60   # supply credited when `_drop_credit` passes and `lb <= BC_DROP_MAX_LB` (extends reach ~170u without shrinking rr)
BC_DROP_MAX_LB = 420.0  # max off-land leg `lb` (after `- BC_ARR_RING` and `* dtr`, ~550u straight) eligible for Supply Drop credit
BC_AT_RING = 120    # an army this close to the strike point is ready to strike
BC_FOOT_NEAR = 350   # our staging structure this close to the base is the strike point (a foothold: our land)
BC_SKIP_T = 20       # s: one `skip` row per army and reason at most this often
BC_PRIO = 4          # the assault's order priority (vanilla's Raze)
BC_TAKE_LIFE = 0.9   # a Resupply order of an army at this life or more is a trip for supply (vanilla's checkUnits sends the heal trip below 0.9): the dispatch takes it, as it takes a
                     # neutral siege (a guess: killplan 20261218-000633, 33 busy rows of Fremen / Smugglers armies at 90-100 % life on Resupply with supply that reaches the base)
SHUTTLE_SOLARI = 20  # ability.Shuttle Solari cost (skip below 20 to avoid vanilla MissingResources Walk downgrade)
BC_FH_MAX_T = 45.0   # hard cap (s after go time `gt`) on Phase-2 foothold hold
BC_FH_STG_D = 450.0  # skip Phase-2 foothold hold when staging is already within this dist of `be`
BC_FH_RING_PW = 250000.0  # skip Phase-2 foothold hold when ready ring power >= this ...
BC_FH_FLOOR_K = 0.75  # ... or >= this share of ring floor `kfl`


def _claim_member(fb, b, cx, helpers, members, army, now, refused, priority=P_RALLY, *, capture=None, march=None):
    """Keep campaign membership, the shared claim and the capture's ownership (map bkstate.CAPTURE_TARGET) in sync at
    every dispatch site. The campaign owns its capture's members: it renews them, and a
    staging or assault claim reassigns them (`ownrel` why reassign). Any other army it asks for strictly: a tie keeps
    the incumbent, so an army a vanilla order holds at P_RALLY stays there (no double command).
    march = (fac, be): a ring / approach renewal at the default priority asks P_RAZE for an army that is a protected marcher
    of the faction's march on `be` (`bks.march_member`) and P_RALLY for every other; a marcher the claim refuses lost its
    ownership (an emergency owner, the main base's defense, a higher claim): its membership ends (`bcmem` loss) before `refused`."""
    if march is not None and capture is None and priority == P_RALLY:
        u = _uid('cmm')
        bks.march_member(fb, b, cx, army, u + 'y', u + 'n', be=march[1], fac=march[0])
        fb.label(u + 'y')
        _claim_member(fb, b, cx, helpers, members, army, now, u + 'lost', P_RAZE)
        fb.op('JAlways', offset=u + 'ok')
        fb.label(u + 'lost')
        bks.march_release(fb, b, cx, helpers, army, 'loss', 'claim')
        fb.op('JAlways', offset=refused)
        fb.label(u + 'n')
        _claim_member(fb, b, cx, helpers, members, army, now, refused, priority)
        fb.label(u + 'ok')
        return
    targets = _global_map(fb, b, cx, bks.CAPTURE_TARGET)
    u = _uid('cm')
    if capture is None:
        _release_owner(fb, b, cx, helpers, army, 'reassign', b.const('f64', priority))
    else:
        owned = b.call('haxe.ds.ObjectMap.get', targets, fb.dyn(army))
        fb.op('JNotNull', reg=owned, offset=u + 'own')
        _claimed(fb, b, cx, army, _ratio(fb, b, priority - 0.5), now, refused, u + 'ask')  # held at >= priority
        fb.label(u + 'own')
        b.call('haxe.ds.ObjectMap.remove', targets, fb.dyn(army))  # the owner renews: its own owned tie would hold
        fb.label(u + 'ask')
    accepted = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=accepted, fun=helpers['claim'], arg0=army, arg1=b.const('f64', priority))
    fb.op('JFalse', cond=accepted, offset=refused)
    b.call('haxe.ds.ObjectMap.set', members, fb.dyn(army), fb.dyn(now))
    if capture is not None:  # the objective is recorded only after acceptance
        b.call('haxe.ds.ObjectMap.set', targets, fb.dyn(army), fb.dyn(capture))


def _march_admit(fb, b, cx, helpers, army, fac, be):
    """Admit `army` to the march on `be` after an accepted send (or as a member already standing in the strike) and renew its
    claim at the assault's priority at once, so the departure never leaves a pass at the rally's. An army that lost its
    membership in this go rejoins only through the route gate (`_arrive_gate`, the ring march's own supply projection: the
    rest of the way is the one it can still walk); a first admission passes. Falls through either way."""
    u = _uid('mka')
    cur = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO), fb.dyn(be))
    fb.op('JNull', reg=cur, offset=u + 'd')
    ov = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.MARCH_OUT), fb.dyn(army))
    fb.op('JNull', reg=ov, offset=u + 'ok')
    gq, oq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=gq, src=cur)
    fb.op('SafeCast', dst=oq, src=ov)
    fb.op('JNotEq', a=oq, b=gq, offset=u + 'ok')  # lost in an older go: a new admission
    _arrive_gate(fb, b, cx, helpers, army, be, u + 'd', u + 'ok', route=True)  # places u + 'ok' after its test
    bks.march_admit(fb, b, cx, helpers, army, fac, be)
    cl = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=cl, fun=helpers['claim'], arg0=army, arg1=b.const('f64', P_RAZE))
    fb.label(u + 'd')


def _march_sweep(fb, b, cx, helpers, my, mlen, fac, be, ph, t):
    """Every pass of a member, in every phase: the records of its armies that no longer hold are deleted and logged (`bcmem`),
    each once. The campaign ends one (`release`): the base is not the one it marches on (a rebound target), no longer an active
    main base (the base fell: completion), at peace with its owner, or the go is over (phase left 2, or a new go). Another owner
    took the army (`loss`): an emergency hold (rotation, operation-zone exit), micro's fight retreat (a Flee Move it has not
    reached), a dying (< LIFE_CRIT) or starving (< DR_HOLD_SUP supply) army, which is the genuine withdrawal. A worm flee or a
    refused claim ends it at the dispatch (`_ready_gate` skip, `_claim_member`). Never a timer: the go's lifetime is the bound."""
    u = 'msw_'  # one sweep per member pass: fixed labels (the smoke test starts at `msw`)
    fb.label('msw')
    bks.own_base_sample(fb, b, cx, fac, t)  # our own base's life and observed loss rate (the main-base Defense's time to fall)
    st = _state(fb, b, cx)
    mg, mbm = _global_map(fb, b, cx, bks.MARCH_GO), _global_map(fb, b, cx, bks.MARCH_BASE)
    k = fb.reg(cx.t('i32'))
    act, why = fb.reg(cx.t('String')), fb.reg(cx.t('String'))
    held = fb.reg(cx.t('bool'))
    ow = b.call('ent.Entity.get_owner', be)
    bs = b.cast(fb.dyn(be), 'ent.Structure')
    a = _army_loop(fb, b, my, mlen, k, u + 'l', u + 'd')
    gv = b.call('haxe.ds.ObjectMap.get', mg, fb.dyn(a))
    fb.op('JNull', reg=gv, offset=u + 'l')
    mb = b.call('haxe.ds.ObjectMap.get', mbm, fb.dyn(a))
    fb.op('JNull', reg=mb, offset=u + 'base')
    fb.op('JNotEq', a=mb, b=fb.dyn(be), offset=u + 'base')
    fb.op('JNull', reg=bs, offset=u + 'tgt')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', bs), offset=u + 'tgt')
    fb.op('JNull', reg=ow, offset=u + 'tgt')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, ow), offset=u + 'peace')
    fb.op('JNotEq', a=ph, b=b.const('i32', 2), offset=u + 'go')
    bks.march_member(fb, b, cx, a, u + 'own', u + 'go', be=be, fac=fac)  # the base's current go (the phase test again is harmless)
    fb.label(u + 'own')
    fb.op('Bool', dst=held, value=False)
    _emerg_held(fb, b, cx, a, held, u + 'ne')
    fb.op('Mov', dst=why, src=fb.string('emergency'))
    fb.op('JAlways', offset=u + 'loss')
    fb.label(u + 'ne')
    flee_owned(fb, b, cx, a, t, u + 'nf')
    fb.op('Mov', dst=why, src=fb.string('flee'))
    fb.op('JAlways', offset=u + 'loss')
    fb.label(u + 'nf')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=_ratio(fb, b, LIFE_CRIT), offset=u + 'dy')
    _arrive_gate(fb, b, cx, helpers, a, be, u + 'st', u + 'k', route=True, march=True)  # starving = cannot arrive with the life (`_arrive_gate`)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'st')
    fb.op('Mov', dst=why, src=fb.string('starved'))
    fb.op('JAlways', offset=u + 'loss')
    fb.label(u + 'dy')
    fb.op('Mov', dst=why, src=fb.string('dying'))
    fb.label(u + 'loss')
    fb.op('Mov', dst=act, src=fb.string('loss'))
    fb.op('JAlways', offset=u + 'rel')
    for lab, name in ((u + 'base', 'base'), (u + 'tgt', 'target'), (u + 'peace', 'peace'), (u + 'go', 'go')):
        fb.label(lab)
        fb.op('Mov', dst=why, src=fb.string(name))
        fb.op('Mov', dst=act, src=fb.string('release'))
        fb.op('JAlways', offset=u + 'rel')
    fb.label(u + 'rel')
    bks.march_release(fb, b, cx, helpers, a, act, why)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')


def _refill_gate(fb, b, cx, a, refill, ok, q=None):
    """Jump to `refill` when army `a` is below BC_DEP_LIFE life or BC_DEP_SUP supply share (it refills first: vanilla's
    resupply takes it); label `ok` is placed after the test (an army without supply passes its supply part). `q`: the
    share register; None allocates a new one where the inline form did (the emitted code stays byte-identical)."""
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=_ratio(fb, b, BC_DEP_LIFE), offset=refill)
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', a), b=b.const('f64', 0), offset=ok)
    if q is None:
        q = fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=q, a=b.call('ent.Army.get_supply', a), b=b.call('ent.Army.get_maxSupply', a))
    fb.op('JSLt', a=q, b=_ratio(fb, b, BC_DEP_SUP), offset=refill)
    fb.label(ok)


def _safe_time(fb, b, cx, dst, no):
    """Read `$Game.inst.state.time` into f64 register `dst`, jumping to `no` if `$Game` / `inst` / `state` is null."""
    gw = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gw, **{'global': cx.global_of('$Game')})
    fb.op('JNull', reg=gw, offset=no)
    gi = b.field(gw, 'inst')
    fb.op('JNull', reg=gi, offset=no)
    gs = b.field(gi, 'state')
    fb.op('JNull', reg=gs, offset=no)
    fb.op('Mov', dst=dst, src=b.field(gs, 'time'))


def _drop_credit(fb, b, cx, fac, be, yes, *, prep=False):
    """Jump to `yes` when our Supply Drop serves the campaign on base `be`: sdrop holds a ready one reserved for the live
    campaign (map `sdcamp`, seen within SD_FRESH s), holds any complete drop (`sdhd`), or it already runs on the base's zone
    (`sdz` expiry still ahead). When `prep=True` (`full=True` reach projections: Pm / gfar / _foot_reach), a Supply Drop already
    started in preparation (`sdpr`, <= ~60 s to ready) also counts so renewal does not cliff-drop Pm during phase 0/1; actual
    dispatch (`full=False`) still requires a complete drop. Falls through otherwise."""
    u = _uid('dc')
    t, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _safe_time(fb, b, cx, t, u + 'n')
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DROP_CAMP), fb.dyn(fac))
    fb.op('JNull', reg=v, offset=u + 'z')
    fb.op('SafeCast', dst=q, src=v)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSLte', a=q, b=b.const('f64', SD_FRESH), offset=yes)
    fb.label(u + 'z')
    # a drop held at all (`sdhd`): the reservation above starts only in phase 1 / 2, and phase 1 needs the projection to reach the
    # base, so a projection that ignored the held drop could never start the muster that reserves it (killplan 120610:
    # 66% of P failed the arrival gate for 85 days with ready drops going to trips, no muster, no drop cast)
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DROP_HELD), fb.dyn(fac))
    fb.op('JNull', reg=v, offset=u + 'p')
    fb.op('SafeCast', dst=q, src=v)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSLte', a=q, b=b.const('f64', SD_FRESH), offset=yes)
    fb.label(u + 'p')
    if prep:
        v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DROP_PREP), fb.dyn(fac))
        fb.op('JNull', reg=v, offset=u + 'h')
        fb.op('SafeCast', dst=q, src=v)
        fb.op('Sub', dst=q, a=t, b=q)
        fb.op('JSLte', a=q, b=b.const('f64', SD_FRESH), offset=yes)
    fb.label(u + 'h')
    z = b.call('ent.Entity.get_zone', be)
    fb.op('JNull', reg=z, offset=u + 'n')
    zv = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, bks.DROP_ZONES, fac), fb.dyn(z))
    fb.op('JNull', reg=zv, offset=u + 'n')
    fb.op('SafeCast', dst=q, src=zv)
    fb.op('JSGt', a=q, b=t, offset=yes)
    fb.label(u + 'n')


def _nodrain_zone(fb, b, cx, fac, z, no):
    """Jump to `no` unless zone `z` is ground where faction `fac`'s armies lose no supply; falls through when it is. The
    one test of both the staging pick (bkcamp/__init__.py) and the arrival projection (`_arrive_gate` through `build_ndland`),
    so they cannot disagree. Mirrors the engine's `Army.isInHostileZone` (f@7338): the zone is in `fac.cacheData.alliedZones`
    (`Faction.computeCacheData`: the zones of every player of our team), or we own it. An Underworld HQ's zone is not in it
    (attribute 1320 is granted by nothing, docs/strategy/Smugglers.md). Not a refill point: only a village resupplies.
    A neutral zone (no owner) is never in it: the drain there is the same as an enemy's. The one more ground is a truce
    partner's zone for a faction holding attribute 456 (`Army_Supply_NoDrain_TruceRegion`: Corrino's Imperial Command; the
    engine reads it on the army, `Faction.hasAttribute` is its owner-level read): at Peace with the zone's owner."""
    u = _uid('nz')
    zo = b.field(z, 'owner')
    fb.op('JEq', a=zo, b=fac, offset=u + 'y')
    fb.op('JNull', reg=zo, offset=u + 'a')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtPeace', _state(fb, b, cx), fac, zo), offset=u + 'a')
    has = cx.fn('ent.Object.hasAttribute')
    ht = [a_.value for a_ in cx.code.types[has.type.value].definition.args]
    hobj, href, hfac = fb.reg(ht[0]), fb.reg(ht[2]), fb.reg(ht[3])
    fb.op('Mov', dst=hobj, src=fac)
    fb.op('Null', dst=href)
    fb.op('Null', dst=hfac)
    hres = fb.reg(cx.t('bool'))
    fb.op('Call4', dst=hres, fun=has.findex.value, arg0=hobj, arg1=b.const('i32', ATB_TRUCE_NODRAIN), arg2=href, arg3=hfac)
    fb.op('JTrue', cond=hres, offset=u + 'y')
    fb.label(u + 'a')
    cd = b.field(fac, 'cacheData')
    fb.op('JNull', reg=cd, offset=no)
    az = b.cast(b.field(cd, 'alliedZones'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=az, offset=no)
    zi = b.field(z, 'id')
    fb.op('JSLt', a=zi, b=b.const('i32', 0), offset=no)
    fb.op('JSGte', a=zi, b=b.field(az, 'length'), offset=no)  # the cache is indexed by zone id: a short array is no
    fb.op('JNull', reg=b.call('hl.types.ArrayObj.getDyn', az, zi), offset=no)
    fb.label(u + 'y')


def build_ndland(cx):
    """aimod_ndland(fac, e) -> distance from e to fac's nearest structure standing on a no-drain zone of fac
    (`_nodrain_zone`; 2^30 if none): `aimod_land` (rules/world.py build_land: zones fac owns) widened to the engine's
    allied zones (a team ally's). The arrival projection's `land`."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity')], cx.t('f64'))
    b = B(fb)
    best = b.const('f64', 1 << 30)
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    structs = b.cast(fb.get(0, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=structs, offset='end')
    n = b.field(structs, 'length')
    i = b.const('i32', 0)
    b.loop_head('loop')
    fb.op('JSGte', a=i, b=n, offset='end')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', structs, i), 'ent.Entity')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset='loop')
    z = b.call('ent.Entity.get_zone', s)
    fb.op('JNull', reg=z, offset='loop')
    _nodrain_zone(fb, b, cx, 0, z, 'loop')
    d = b.call('ent.Entity.getDistTo', 1, s)
    fb.op('JSGte', a=d, b=best, offset='loop')
    fb.op('Mov', dst=best, src=d)
    fb.op('JAlways', offset='loop')
    fb.label('end')
    fb.op('Ret', ret=best)
    return fb.build()


def _detour(fb, b, cx, e, bb, leg):
    """A new f64 register: the walk's detour = route length `leg` / straight distance from `e` to `bb` (>= 1; 1 when no route is read:
    `e` None, a zero distance, or a route not longer than the line). The one correction for the credit of our own land: the credit
    (`aimod_ndland`) is a straight distance, the army walks the zone route over that ground too, so every projection that
    credits it (`_arrive_gate`, the muster's village gate) multiplies the credit by this, and count, march, sweep and muster read one leg."""
    u = _uid('dtr')
    dtr = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dtr, src=b.const('f64', 1))
    if e is None:
        return dtr
    dd = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dd, src=b.call('ent.Entity.getDistTo', e, bb))
    fb.op('JSLte', a=dd, b=b.const('f64', 0), offset=u + 'nd')
    fb.op('JSLte', a=leg, b=dd, offset=u + 'nd')
    fb.op('SDiv', dst=dtr, a=leg, b=dd)
    fb.label(u + 'nd')
    return dtr


def build_agate(cx, helpers, *, full=False, route=False, march=False, idle=False):
    """aimod_agate_*(army, base) -> bool: the arrival gate of one flag set, emitted once (not inlined at each of its ~14 call sites: it was a
    third of `build_bk_campaign`'s frame); true = pass, false = refill. `_arrive_gate` calls it. The march's refill gate: jump to `refill` when army `a` is below BC_DEP_LIFE life, or cannot arrive at the ring and fight there
    with enough life; label `ok` is placed after the test (an army without supply passes). Projection: supply on arrival = supply - SUP_U x
    the leg walked off our own land to the ring (REVERSING / GENERAL: 50 supply a day off our land, ~0.28-0.35 per unit), less the
    ring fight's drain (BC_ARR_FIGHT_S s, none under a Supply Drop); what is short is walked at 0 supply, which costs up to the whole
    max health a day (`Army_Supply_NoSupplies_MaxHealthDamageRatio` 1, a day = 30 s = 50 supply), so the army must keep BC_DEP_LIFE
    life at the end (BC_ARR_LIFE_DMG on a damaged main base). Not a supply share: the old floor (43b2ab7: arrive with 0.5 of max,
    0.15 marching) refused every walk a stack could make with life to spare (killplan 20261217-231522: Harkonnen's / Smugglers'
    0.4-0.9M `gfar` for 900 s while the leader closed on 30k; user: an army that arrives with enough life after the drain counts and
    marches). `aimod_ndland` (build_ndland) = the distance to the army's faction's nearest structure on a zone where its armies don't
    drain (`_nodrain_zone`: the game's own `alliedZones`); the leg is the base's distance to it or the army's route, the shorter.
    `route`: the leg is the length of the zone-route walk the movers order (`aimod_rlen`: hops of `aimod_route`, killplan 20261217-203635:
    Fremen's 10 armies passed the straight-line gate at ~97 supply for a route twice as long and the tail went dry 61 from Ulval);
    the base-kill callers pass it, the village presses (vanilla orders) keep the straight line.
    `march`: the same projection for an army already on the march (the sweep's, the go's and the wave's starving test: one test decides
    who is counted, sent and pulled, no count -> march -> pull flip-flop): no entry life floor, the life it has now less the days it would
    walk dry is the test; and only while the way back to our land is shorter than the walk still ahead (nearer the ring than home, it walks on).
    `full`: the same projection for the army at its max supply and whole (diagnostic split of the gate's refusals in the
    `pmx` row: it still refuses when the walk itself costs more than the army can carry, whatever its supply now).
    `idle` (with `full`): the max supply is credited only to an army vanilla's idle resupply will take (supply share under
    BC_VAN_SUP, `AI_UnitSupply_LowValue`: a Resupply trip to a village refills it, then it is the dispatch's again); at or above it
    nothing refills the army, so it is judged at the supply it has. One supply for the member's reach test (`gfar`, `nrch`, Pm's
    `sh`) and the dispatch's refill gate: killplan 20261218-052625, go 1: 12 of Smugglers' 15 armies stood 100 s at su 99-93 %
    (no drain on our ground, no trip: vanilla starts one under 90 %), `gfar` passed them at max supply (`sh` 426k, Pm 652k opened the
    go) and the dispatch refused them `skip refill` (the walk missed BC_DEP_LIFE by the 1-7 % share): held, never sent, never `gofoot`."""
    fb = FB(cx, [cx.t('ent.Army'), cx.t('ent.Entity')], cx.t('bool'))
    b = B(fb)
    a, be, refill, ok = 0, 1, 'no', 'yes'  # the arguments' registers; the labels the body jumps to
    u = _uid('ag')
    if not (full or march):
        fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=_ratio(fb, b, BC_DEP_LIFE), offset=refill)
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', a), b=b.const('f64', 0), offset=ok)
    fac = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=fac, src=b.call('ent.Entity.get_owner', a))
    e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=e, src=a)
    bb = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=bb, src=be)
    lb, leg, lf, fc, rr = (fb.reg(cx.t('f64')) for _ in range(5))
    # life floor at the end of the ring fight and the fight's own supply cost: a Supply Drop held for the campaign (or running on
    # the base's zone) ends the projection inside the base's zone, where it protects the army (no drain, +80 / day): no fight cost
    cr = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=cr, value=False)
    fb.op('Mov', dst=rr, src=b.const('f64', BC_ARR_RING))
    fb.op('Mov', dst=lf, src=_ratio(fb, b, BC_DEP_LIFE))
    fb.op('Mov', dst=fc, src=_ratio(fb, b, BC_ARR_FIGHT_S * SUP_DRAIN_S))
    _drop_credit(fb, b, cx, fac, bb, u + 'cr', prep=full)
    fb.op('JAlways', offset=u + 'nc')
    fb.label(u + 'cr')
    fb.op('Bool', dst=cr, value=True)
    fb.op('Mov', dst=fc, src=b.const('f64', 0))
    fb.label(u + 'nc')
    if march:
        # an army already walking is pulled only when the rest of the WALK runs it dry past the life floor, not for the ring fight's drain: the
        # entry test (count / send) charges the fight, and the pull must not (killplan 20261218-040226: 12 Smugglers marchers `bcmem loss
        # starved` 50-170 from the ring point at supply 58 %, the stack that passed the entry test at 100 %; released there they stood in the
        # open and Fremen's ring went in alone, 552k vs D 1.12M). Turning back costs the same walk's drain and forfeits the fight
        fb.op('Mov', dst=fc, src=b.const('f64', 0))
    fb.op('Call2', dst=lb, fun=helpers['ndland'], arg0=fac, arg1=bb)
    # one attempt = the leg of one route read, then the projection's tail. `_arrive_gate` for a route caller (the base-kill column) tries the SCREENED
    # walk first (`aimod_rlenws`: the leg of `aimod_route_scr`, screen.py) and, when the gate refuses it, the plain walk: a screened route that
    # starves the column is never taken, so the screen cannot turn a pass into a `skip starved` hold (the bound is this gate, no constant). The
    # answer is kept in map `bcsrk` army -> 1 / 0 for the movers and `aimod_rlenm` (the go's walk times)
    lb0, lf0, fc0 = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Mov', dst=lb0, src=lb)
    fb.op('Mov', dst=lf0, src=lf)
    fb.op('Mov', dst=fc0, src=fc)

    def attempt(rl, okl, faill, sfx):
        u2 = u + sfx
        fb.op('Mov', dst=lb, src=lb0)
        fb.op('Mov', dst=lf, src=lf0)
        fb.op('Mov', dst=fc, src=fc0)
        if rl is not None:  # the walk the campaign's movers order: the zone route's hops, not the straight line
            fb.op('Call3', dst=leg, fun=rl, arg0=e, arg1=bb, arg2=b.const('f64', BC_ARR_RING + BC_KS_AT))
        else:  # a vanilla order (a village press / siege): vanilla paths it
            fb.op('Mov', dst=leg, src=b.call('ent.Entity.getDistTo', e, bb))
        dtr = _detour(fb, b, cx, e, bb, leg) if route else _detour(fb, b, cx, None, None, None)
        fb.op('Sub', dst=leg, a=leg, b=rr)
        fb.op('JSGte', a=leg, b=b.const('f64', 0), offset=u2 + 'p')
        fb.op('Mov', dst=leg, src=b.const('f64', 0))
        fb.label(u2 + 'p')
        # a damaged base (no regen) is finished by what arrives, not by what arrives whole: killplan 590cda3d, hp 29, Fremen's four armies at
        # 100% supply 450-480 out went `skip refill` for 300 s while the ring melted. Only a main base target: the muster's foothold village
        # and the press's village (muster.py `mgt`, strat.py `chb` / `kcb`) are worn down by sieges and keep the normal floor
        mbs_ = b.as_a(bb, 'ent.Structure', u2 + 'o3')
        fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', mbs_), offset=u2 + 'o3')
        fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', bb), b=_ratio(fb, b, BC_DMG_LIFE), offset=u2 + 'o3')
        fb.op('Mov', dst=lf, src=_ratio(fb, b, BC_ARR_LIFE_DMG))
        fb.label(u2 + 'o3')
        fb.op('Sub', dst=lb, a=lb, b=rr)
        fb.op('JSGte', a=lb, b=b.const('f64', 0), offset=u2 + 'm')
        fb.op('Mov', dst=lb, src=b.const('f64', 0))
        fb.label(u2 + 'm')
        # the credit for our land is a straight distance (the base to our nearest structure), but the army walks the zone route to it and on: the
        # same detour applies to the ground it walks off our land (killplan 20261218-005819 go 3: Smugglers' route ran 1.3 x the straight
        # line, the projection let 135 max supply walk and the tail starved 222 from the base)
        fb.op('Mul', dst=lb, a=lb, b=dtr)
        fb.op('JSLte', a=leg, b=lb, offset=u2 + 'c')
        fb.op('Mov', dst=leg, src=lb)
        fb.label(u2 + 'c')
        if march:
            # past the point of no return: an army that is nearer the ring than our land is pulled by nothing the projection says. Turning back
            # walks the same dry ground farther (home 400+ against a ring 60-190 away) and gives up the fight, so the release only moved the army
            # from a late ring to a dry walk home (killplan 20261218-043714: Smugglers' 10 of 13 marchers `bcmem loss starved` / `refill` 72-87
            # and 192-199 from the ring, at 20 % supply, 75 % life; two worm flees and the focus detours had cost ~40 s of drain the
            # straight-line SUP_U never charged; the ring got 2). Dying (< LIFE_CRIT) still releases it (`_march_sweep`)
            bk = fb.reg(cx.t('f64'))
            fb.op('Call2', dst=bk, fun=helpers['ndland'], arg0=fac, arg1=e)
            fb.op('Mul', dst=bk, a=bk, b=dtr)  # the same route detour the credit of our land carries
            fb.op('JSLt', a=leg, b=bk, offset=okl)
        # supply on arrival, less the fight's cost: what is short is walked at 0 supply, up to the whole max health a day
        # (DRY_DEATH_D / REVERSING "Supply Drop", `Army_Supply_NoSupplies_MaxHealthDamageRatio` 1: 50 supply short = 1 day = all the life)
        fb.op('Mul', dst=leg, a=leg, b=_ratio(fb, b, SUP_U))
        sup = fb.reg(cx.t('f64'))
        fb.op('Mov', dst=sup, src=b.call('ent.Army.get_supply', a))
        if full:
            if idle:
                sq = fb.reg(cx.t('f64'))
                fb.op('SDiv', dst=sq, a=sup, b=b.call('ent.Army.get_maxSupply', a))
                fb.op('JSGte', a=sq, b=_ratio(fb, b, BC_VAN_SUP), offset=u2 + 'vs')
            fb.op('Mov', dst=sup, src=b.call('ent.Army.get_maxSupply', a))
            if idle:
                fb.label(u2 + 'vs')
        fb.op('JFalse', cond=cr, offset=u2 + 'nd')
        if not march:
            # No Supply Drop credit without a real foothold (`lb > BC_DROP_MAX_LB`, ~550u straight): a drop burned
            # mid-march cannot cover the ring fight too, so skip +SD_DROP_BONUS and restore ring fight cost `fc`.
            fb.op('JSLte', a=lb, b=b.const('f64', BC_DROP_MAX_LB), offset=u2 + 'dc')
            fb.op('Mov', dst=fc, src=_ratio(fb, b, BC_ARR_FIGHT_S * SUP_DRAIN_S))
            fb.op('JAlways', offset=u2 + 'nd')
            fb.label(u2 + 'dc')
        fb.op('Add', dst=sup, a=sup, b=b.const('f64', SD_DROP_BONUS))
        fb.label(u2 + 'nd')
        fb.op('Sub', dst=leg, a=sup, b=leg)
        fb.op('Sub', dst=leg, a=fc, b=leg)  # the supply it falls short of (<= 0: none)
        fb.op('JSLte', a=leg, b=b.const('f64', 0), offset=okl)
        fb.op('Mul', dst=leg, a=leg, b=_ratio(fb, b, 1 / (SUP_DRAIN_S * 30)))  # days at 0 supply = the max health ratio lost
        if full:  # any life: the projection of the army at its max supply and whole
            fb.op('Mov', dst=fc, src=_ratio(fb, b, 1))
        else:
            fb.op('Mov', dst=fc, src=b.call('ent.Entity.get_lifeRatio', a))
        fb.op('Sub', dst=fc, a=fc, b=leg)
        fb.op('JSLt', a=fc, b=lf, offset=faill)

    if route:
        one, zero_ = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        fb.op('Mov', dst=one, src=b.const('f64', 1))
        fb.op('Mov', dst=zero_, src=b.const('f64', 0))
        scr_m = _global_map(fb, b, cx, 'bcsrk')
        attempt(helpers['rlenws'], u + 'k1', u + 'f1', 'a')
        fb.label(u + 'k1')
        b.call('haxe.ds.ObjectMap.set', scr_m, fb.dyn(a), fb.dyn(one))
        fb.op('JAlways', offset=ok)
        fb.label(u + 'f1')
        b.call('haxe.ds.ObjectMap.set', scr_m, fb.dyn(a), fb.dyn(zero_))
        attempt(helpers['rlenw'], ok, refill, 'b')
    else:
        attempt(None, ok, refill, 'a')
    fb.label(ok)
    t = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=t, value=True)
    fb.op('Ret', ret=t)
    fb.label(refill)
    f = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=f, value=False)
    fb.op('Ret', ret=f)
    return fb.build()


def _arrive_gate(fb, b, cx, helpers, a, be, refill, ok, *, full=False, route=False, march=False, idle=False):
    """Jump to `refill` when army `a` fails the arrival gate toward `be` (`build_agate`, built once per flag set by behave.py), fall through
    to `ok` (placed here) when it passes."""
    fn = helpers[('agate', full, route, march, idle)]
    args = []
    for r, t in ((a, 'ent.Army'), (be, 'ent.Entity')):
        if fb.regs[r] != cx.t(t):
            v = fb.reg(cx.t(t))
            fb.op('Mov', dst=v, src=r)
            r = v
        args.append(r)
    res = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=res, fun=fn, arg0=args[0], arg1=args[1])
    fb.op('JFalse', cond=res, offset=refill)
    fb.label(ok)


def _foot_reach(fb, b, cx, helpers, fac, c, be, ms, out):
    """`out` (a bool register) = capturing village `c` puts the base `be` inside the march's reach: the projection of
    `_arrive_gate(full=True)` for an army of max supply `ms` (an f64 register) standing on our land (with `_drop_credit(prep=True)`
    matching `_arrive_gate(full=True)`, gated on `lb <= BC_DROP_MAX_LB`). The walk off the no-drain ground to the ring is
    min(`aimod_ndland`(base), the distance of `c` to the base, as `c` becomes our land) - BC_ARR_RING (floored at 0); it costs
    SUP_U per unit and the army must keep BC_DEP_LIFE life after the dry rest of the walk and the ring fight (`_arrive_gate`)."""
    u = _uid('fr')
    d, lb, cap, rr, fc = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=rr, src=b.const('f64', BC_ARR_RING))
    fb.op('Mov', dst=fc, src=_ratio(fb, b, BC_ARR_FIGHT_S * SUP_DRAIN_S))
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', c, be))
    fb.op('Call2', dst=lb, fun=helpers['ndland'], arg0=fac, arg1=be)
    fb.op('JSLte', a=lb, b=d, offset=u + 'a')
    fb.op('Mov', dst=lb, src=d)
    fb.label(u + 'a')
    fb.op('Sub', dst=lb, a=lb, b=rr)
    fb.op('JSGte', a=lb, b=b.const('f64', 0), offset=u + 'b')
    fb.op('Mov', dst=lb, src=b.const('f64', 0))
    fb.label(u + 'b')
    fb.op('JSGt', a=lb, b=b.const('f64', BC_DROP_MAX_LB), offset=u + 'nc')
    _drop_credit(fb, b, cx, fac, be, u + 'cr', prep=True)
    fb.op('JAlways', offset=u + 'nc')
    fb.label(u + 'cr')
    fb.op('Mov', dst=fc, src=b.const('f64', -SD_DROP_BONUS))
    fb.label(u + 'nc')
    fb.op('Mul', dst=lb, a=lb, b=_ratio(fb, b, SUP_U))
    # the shortfall the army may walk dry: (1 - BC_DEP_LIFE) of a day's 50 supply, less the ring fight's drain (`_arrive_gate`)
    fb.op('Add', dst=cap, a=ms, b=_ratio(fb, b, (1 - BC_DEP_LIFE) * SUP_DRAIN_S * 30))
    fb.op('Sub', dst=cap, a=cap, b=fc)
    fb.op('Bool', dst=out, value=True)
    fb.op('JSLte', a=lb, b=cap, offset=u + 'c')
    fb.op('Bool', dst=out, value=False)
    fb.label(u + 'c')


def _foreign_order(fb, b, cx, orders, army, yes, ot=None, oo=None):
    """Jump to `yes` when `army` is in an order of `orders` other than Patrol (the idle order vanilla and the muster leave an
    army in: `aimod_free` and the muster's entry already read it as free, so the strike's ready test must too; killplan
    122247: Harkonnen's 82 `skip busy` rows at its staging while its M counted them, the go sent one army at a time); falls
    through otherwise, also for null `orders`. `ot` (an i32 register, optional): the AIOrderType index of the order that
    holds the army (thresholds MILITARY 1, DEFENSE 2, RESUPPLY 4, DISCOVERY 5), `oo` (an AIOrder register): that order, both
    set before the jump to `yes`."""
    u = _uid('fo')
    k = fb.reg(cx.t('i32'))
    fb.op('JNull', reg=orders, offset=u + 'd')
    fb.op('Mov', dst=k, src=b.field(orders, 'length'))
    b.loop_head(u + 'o')
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset=u + 'd')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, k), 'logic.ai.AIOrder', u + 'o')
    idx = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=idx, value=b.field(o, 'type'))
    fb.op('JEq', a=idx, b=b.const('i32', PATROL), offset=u + 'o')
    ou = b.field(o, 'units')
    fb.op('JNull', reg=ou, offset=u + 'o')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', ou, fb.dyn(army)), offset=u + 'o')
    if ot is not None:
        fb.op('Mov', dst=ot, src=idx)
    if oo is not None:
        fb.op('Mov', dst=oo, src=o)
    fb.op('JAlways', offset=yes)
    fb.label(u + 'd')


def _takeable(fb, b, cx, army, ot, oo, be, no):
    """The one test of "the base outranks this siege" (the dispatch's take in `_ready_gate`, and M / Pm in numbers.py count
    such an army as available): `ot` / `oo` = the order type index and the AIOrder `_foreign_order` found for the army; falls
    through when it is a Discovery order, a Resupply at >= BC_TAKE_LIFE, or a pre-Action Military order of priority under
    BC_PRIO on a structure (never any village order already in phase >= ACTION, so an Annex / Pillage / Liberate in Action
    finishes its militia fight / occupation instead of wasting cleared militia; never a leader-village press released by
    `press_late`; never the army's own faction's running foothold capture in map `bcfan`: go.py holds that member out of
    the go; nor a neutral village within BC_FOOT_NEAR of the base), else jumps to `no`."""
    u_ok = _uid('tk')
    # a Discovery (scouting, claim priority 10) is never worth an army the campaign wants; a Resupply of an army at BC_TAKE_LIFE or more
    # is a supply trip, not a heal (killplan 20261218-000633: 20 Discovery and ~30 Resupply busy rows of healthy armies of Fremen / Smugglers
    # while the coalition's ring read 0-16k). The refill gate that follows in `_ready_gate` still decides whether it can arrive
    fb.op('JEq', a=ot, b=b.const('i32', DISCOVERY), offset=u_ok)
    fb.op('JNotEq', a=ot, b=b.const('i32', RESUPPLY), offset=u_ok + 'm')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', army), b=_ratio(fb, b, BC_TAKE_LIFE), offset=no)
    fb.op('JAlways', offset=u_ok)
    fb.label(u_ok + 'm')
    fb.op('JNotEq', a=ot, b=b.const('i32', MILITARY), offset=no)
    fb.op('JSGte', a=b.field(oo, 'priority'), b=b.const('i32', BC_PRIO), offset=no)
    # Any Military village siege already in Action (or Retreat) finishes its militia fight / occupation (Annex / Pillage / Liberate),
    # whether on a neutral, third-party, or leader village — never strip armies mid-Action and waste cleared militia
    fb.op('JSGte', a=b.field(oo, 'phase'), b=b.const('i32', ACTION), offset=no)
    vs = b.as_a(b.call('logic.ai.AIOrder.getTarget', oo), 'ent.Structure', no)
    ve = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ve, src=vs)
    bl = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=bl, src=be)
    # the leader's own village (a press: Annex / Liberate / Pillage): taken too while the order is still walking in or engaging, never once
    # it is in Action (guarded above). User 2026-12-18: once the go fires the stack goes; overturns 91ac76e / c6c27ad's
    # "never taken" (the press served the plan only while the campaign stayed in attrition: `strat drop why camp` ends it at the go anyway)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ve), b=b.call('ent.Entity.get_owner', bl), offset=u_ok + 'v')
    # ... nor once a `press` response released it (the go's due passed with the army not on the ring: bkstate `press_late`), else the go's
    # dispatch would take back what the press was freed for each pass
    bks.press_late(fb, b, cx, b.call('ent.Entity.get_owner', army), be, army, u_ok + 'pk')
    fb.op('JAlways', offset=no)
    fb.label(u_ok + 'pk')
    fb.op('JAlways', offset=u_ok)
    fb.label(u_ok + 'v')
    # a neutral village within BC_FOOT_NEAR of the base is a foothold / stepping stone (annex/scoring.py FOOT_W weights vanilla's
    # Annex of it toward the base): its Annex is the campaign's own ground-taking, so the dispatch never breaks it (killplan
    # 20261217-203635: the go took Fremen's 10 armies out of the Tuo-Al'mah Annex 104 s in, 313 from Arrakeen, left them on neutral
    # land 45 s, marched them out starving and they ended piecemeal at Ulval). `bcfan` only knows the muster's own picks.
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', ve), offset=u_ok + 'f')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ve, bl), b=b.const('f64', BC_FOOT_NEAR), offset=no)
    fb.label(u_ok + 'f')
    fan = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(b.call('ent.Entity.get_owner', army)))
    fb.op('JNull', reg=fan, offset=u_ok)
    fas = b.cast(fan, 'ent.Structure')
    fb.op('JNull', reg=fas, offset=u_ok)
    fae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=fae, src=fas)
    fb.op('JEq', a=fae, b=ve, offset=no)
    fb.label(u_ok)


def _leader_press(fb, b, cx, ot, oo, be, no):
    """The complement of `_takeable`'s owner test: falls through when the order `oo` (type index `ot`) is a Military siege
    of priority under BC_PRIO on a structure the base `be`'s owner holds (a leader-village press: Annex / Liberate / Pillage),
    else jumps to `no`. Only M / Pm's entry reach reads it (numbers.py): the dispatch still never takes such an army."""
    fb.op('JNotEq', a=ot, b=b.const('i32', MILITARY), offset=no)
    fb.op('JSGte', a=b.field(oo, 'priority'), b=b.const('i32', BC_PRIO), offset=no)
    vs = b.as_a(b.call('logic.ai.AIOrder.getTarget', oo), 'ent.Structure', no)
    ve = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ve, src=vs)
    bl = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=bl, src=be)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ve), b=b.call('ent.Entity.get_owner', bl), offset=no)


def _ready_gate(fb, b, cx, helpers, orders, army, t, why, skip, *, refill, worm=None, be=None):
    """The one eligibility of the base-kill strike, for the commit (go.py counts the ready attackers) and the dispatch
    (go.py's march to the ring point, raze.py's waves): the same army ids, the same checks. Jump to `skip` with the reason
    in String register `why` when the army (any order holds it: busy; dying; refilling when `refill`; waiting out a strike
    or a worm: hold / worm, to `worm` when given; a claim above the raze's P_RAZE: claim) is not available; fall through
    when it is. A non-mutating test: the claims themselves stay with `_claim_member` (the one write is the diagnostic map
    `bcbo` army -> AIOrderType index of the order that made it busy, cleared at each call, read by `_log_skip`).

    The dispatch calls (refill gate on, no `worm` label: go.py's ring march, raze.py's first-wave dispatch) outrank a vanilla
    siege: an army in a Military order of priority under BC_PRIO (an Annex / Pillage / Liberate walking siege) on a structure
    that is not the base owner's (a neutral or third-party village; killplan 134810 / 125641: all 57 + 41 of Harkonnen's busy
    rows were Annex sieges of neutral villages 530-1260 from the base, with its armies at 310-550 supply) is taken out of
    that order (`_take_army`: the order's other armies keep it) once every other test here has passed, and the caller's claim
    follows. A siege of the base owner's own village is never taken (it serves the plan), nor an order of priority BC_PRIO or
    more, nor any other order type. The count call (`worm` given) counts takeable orders as ready without taking them."""
    u = _uid('rg')
    can_take = refill and be is not None
    take = can_take and worm is None
    tk = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=tk, value=False)
    oo = fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('Null', dst=oo)
    bom = _global_map(fb, b, cx, bks.BUSY_ORD)
    b.call('haxe.ds.ObjectMap.remove', bom, fb.dyn(army))
    ot = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ot, src=b.const('i32', -1))
    _foreign_order(fb, b, cx, orders, army, u + 'bz', ot, oo)
    fb.op('JAlways', offset=u + 'od')
    fb.label(u + 'bz')
    if can_take:
        _takeable(fb, b, cx, army, ot, oo, be, u + 'nt')
        if take:
            fb.op('Bool', dst=tk, value=True)
        fb.op('JAlways', offset=u + 'od')
    fb.label(u + 'nt')
    b.call('haxe.ds.ObjectMap.set', bom, fb.dyn(army), fb.dyn(ot))
    fb.op('Mov', dst=why, src=fb.string('busy'))  # in a strike, a Resupply after a flee, a heal trip: not ours to send
    fb.op('JAlways', offset=skip)
    fb.label(u + 'od')
    # micro's fight retreat owns an army on an accepted Flee Move to a point it hasn't reached (`flee_owned`, the one test every
    # order giver uses): the campaign neither counts nor sends it until it arrives (killplan 125641: Fremen 2717 was sent at the
    # base every 5-10 g and fled back to 796,742 each time, g3568-3750). It rejoins through the ring like any army
    flee_owned(fb, b, cx, army, t, u + 'nf')
    fb.op('JAlways', offset=u + 'ho')
    fb.label(u + 'nf')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', army), b=_ratio(fb, b, LIFE_CRIT), offset=u + 'dy')
    if refill:
        _arrive_gate(fb, b, cx, helpers, army, be, u + 'rf', u + 'rk', route=True)
    e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=e, src=army)
    r = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=r, fun=helpers['striking'], arg0=e)
    fb.op('JTrue', cond=r, offset=u + 'ho')
    fb.op('Call1', dst=r, fun=helpers['wormonly'], arg0=e)
    fb.op('JTrue', cond=r, offset=u + 'wm')
    # Active non-main-base village occupation (e.g. muster footalt Pillage / footann Annex with no vanilla AIOrder): let it finish
    fb.op('Call1', dst=r, fun=helpers['occhold'], arg0=army)
    fb.op('JTrue', cond=r, offset=u + 'ho')
    _claimed(fb, b, cx, army, _ratio(fb, b, P_RAZE), t, u + 'cl', u + 'ok')
    for lab, name in ((u + 'dy', 'dying'), (u + 'rf', 'refill'), (u + 'ho', 'hold'), (u + 'wm', 'worm'), (u + 'cl', 'claim')):
        if lab == u + 'rf' and not refill:
            continue
        fb.label(lab)
        fb.op('Mov', dst=why, src=fb.string(name))
        fb.op('JAlways', offset=worm if (name == 'worm' and worm) else skip)
    fb.label(u + 'ok')
    if take:
        fb.op('JFalse', cond=tk, offset=u + 'tx')
        fb.op('Bool', dst=tk, value=False)
        fo = fb.reg(cx.t('ent.Faction'))
        fb.op('Mov', dst=fo, src=b.call('ent.Entity.get_owner', army))
        te, ta = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=ta, src=army)
        # a Resupply / Discovery order has no structure target to name: logged without `vil`, taken all the same
        fb.op('Mov', dst=te, src=b.as_a(b.call('logic.ai.AIOrder.getTarget', oo), 'ent.Structure', u + 'tn'))
        _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fo, 'kind')), ('act', 'take'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('a', ta), ('vil', te), ('bo', ot), ('ph', b.field(oo, 'phase'))])
        fb.op('JAlways', offset=u + 'tk')
        fb.label(u + 'tn')
        _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fo, 'kind')), ('act', 'take'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('a', ta), ('bo', ot), ('ph', b.field(oo, 'phase'))])
        fb.label(u + 'tk')
        _take_army(fb, b, cx, oo, army)
    fb.label(u + 'tx')


def _log_skip(fb, b, cx, helpers, fac, be, army, why, done):
    """`bcamp` act skip: this army is not sent / counted, and why (one row per army and 20 s; `done` when throttled).
    `bo` = the AIOrderType index of the order behind a `busy` (1 Military, 2 Defense, 4 Resupply, 5 Discovery; -1: no
    order read this pass, any other why): the live answer to which vanilla order holds the army out of the wave."""
    _throttle(fb, b, cx, 'bcskp', army, BC_SKIP_T, done)
    e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=e, src=army)
    d = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', e, be))
    bo = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=bo, src=b.const('i32', -1))
    bov = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.BUSY_ORD), fb.dyn(army))
    bon = _uid('lsb')
    fb.op('JNull', reg=bov, offset=bon)
    fb.op('SafeCast', dst=bo, src=bov)
    fb.label(bon)
    # life / supply share now (percent; supply 100 for an army without supply): which floor a `refill` refused it on (killplan
    # 161849: Fremen's whole ring of 10 went `skip refill` 25-70 s after it formed, g2510-2555, no row said life or supply)
    sk_hp = b.call('ent.Entity.get_lifeRatio', army)
    sk_su = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sk_su, src=_ratio(fb, b, 1))
    _supply_share(fb, b, cx, army, bon + 's', q=sk_su)
    fb.label(bon + 's')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'skip'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('a', e), ('why', why), ('d', d),
                                          ('bo', bo), ('hp%', sk_hp), ('su%', sk_su)])


def _march_slot(fb, b, cx, name, z, skip):
    """The march's send slot for walker `z` (map `name`): a walker whose Move ended (no action) is sent its next hop at once; one still
    walking at most every BC_MOVE_T s (jumps to `skip` otherwise). A hop ends where the zone route's next centre is, and the old fixed slot left
    every army idle from its arrival to the next slot: armies whose hops are long enough to fill the slot never idled (killplan 020953 go 2380,
    Harkonnen: hop 231 for the westmost army, 152 for the other six, which stood 12 s per slot at the zone edge; 150 behind after two slots,
    then a lone army met 51k Atreides at raw 6). Walking continuously, a stack keeps the spacing it left with. go.py's march and raze.py's
    wave loop use it."""
    u = _uid('ms')
    fb.op('JNull', reg=b.call('ent.Entity.getActionDesc', z), offset=u + 'i')
    _throttle(fb, b, cx, name, z, BC_MOVE_T, skip)
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'i')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, name), fb.dyn(z), fb.dyn(b.field(_state(fb, b, cx), 'time')))
    fb.label(u + 'd')


def _march_join(fb, b, cx, z, fac, t, zx, zy, join):
    """The stack's fight (heal/retreat.py `_rt_march`: a fight with one of our marchers that the whole march holds, map `mfx` / `mfy` / `mft`
    by faction, fresh for MARCH_JOIN_T s) calls the marcher `z` between FLEE_R and MARCH_JOIN_R of it straight in, not by its own route hop:
    a stack plows through fights as one stack (killplan 020953: the front half fought, the rear half walked on to a waypoint 100-135 away).
    Sets (zx, zy) to the fight point and jumps to `join`; otherwise falls through. The one join both march loops use (go.py `gz_mv`, raze.py's
    wave loop)."""
    u = _uid('mj')
    # a marcher inside the fight (within FLEE_R of the point `_rt_march` stamped in `mex` / `mey` / `met` while one of ours is engaged,
    # whatever the balance) goes to the fight point too: falling through sent it on along its route (the ring point), out of the fight
    # it was in, while the marchers behind were called in (killplan 071904 g1395)
    emx = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'mex'), fb.dyn(fac))
    fb.op('JNull', reg=emx, offset=u + 'c')
    emy = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'mey'), fb.dyn(fac))
    fb.op('JNull', reg=emy, offset=u + 'c')
    emt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'met'), fb.dyn(fac))
    fb.op('JNull', reg=emt, offset=u + 'c')
    efx, efy, eft, ed, ed2 = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('SafeCast', dst=efx, src=emx)
    fb.op('SafeCast', dst=efy, src=emy)
    fb.op('SafeCast', dst=eft, src=emt)
    fb.op('Sub', dst=eft, a=t, b=eft)
    fb.op('JSGt', a=eft, b=b.const('f64', MARCH_JOIN_T), offset=u + 'c')
    _dist2(fb, b, z, efx, efy, ed, ed2)
    fb.op('JSGt', a=ed, b=b.const('f64', FLEE_R * FLEE_R), offset=u + 'c')
    fb.op('Mov', dst=zx, src=efx)
    fb.op('Mov', dst=zy, src=efy)
    fb.op('JAlways', offset=join)
    fb.label(u + 'c')
    jmx = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'mfx'), fb.dyn(fac))
    fb.op('JNull', reg=jmx, offset=u)
    jmy = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'mfy'), fb.dyn(fac))
    fb.op('JNull', reg=jmy, offset=u)
    jmt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'mft'), fb.dyn(fac))
    fb.op('JNull', reg=jmt, offset=u)
    jfx, jfy, jft, jd, jd2 = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('SafeCast', dst=jfx, src=jmx)
    fb.op('SafeCast', dst=jfy, src=jmy)
    fb.op('SafeCast', dst=jft, src=jmt)
    fb.op('Sub', dst=jft, a=t, b=jft)
    fb.op('JSGt', a=jft, b=b.const('f64', MARCH_JOIN_T), offset=u)
    _dist2(fb, b, z, jfx, jfy, jd, jd2)
    fb.op('JSLte', a=jd, b=b.const('f64', FLEE_R * FLEE_R), offset=u)  # already in the fight
    fb.op('JSGt', a=jd, b=b.const('f64', MARCH_JOIN_R * MARCH_JOIN_R), offset=u)
    fb.op('Mov', dst=zx, src=jfx)
    fb.op('Mov', dst=zy, src=jfy)
    fb.op('JAlways', offset=join)
    fb.label(u)


def _late_member_wave(fb, b, cx, fac, be, t, gt, join):
    """A member that has not launched in this go `join` s after the strike commit is a late member (a far member whose
    armies walk in one by one: killplan 134810, Harkonnen's three `wave` rows K 26k / 26k / 58k, each one army alone into the
    guns 40-130 s after Fremen's 358k wave, nw 0 on the first): it joins the coalition's wave like a second wave of the
    committing member. Stamps its wave gone time with the commit time (raze.py's `dgone`: an army reaching the ring after
    `join` s waits for the pack bar, BC_WAVE2_K x the first wave's power) and its first wave power (`bcdepw`) with the
    coalition's ring + arriving peak of this go (`bcsap`, an upper bound of the first wave). Nothing happens before the
    commit, for a member that already launched or joined (its stamp is from this go), or without a peak. Called at the
    entry of the direct raze (raze.py `go_dr`); the rest of the raze is unchanged."""
    u = _uid('lw')
    done = u + 'd'
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(be))
    fb.op('JNull', reg=sv, offset=done)
    sq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=sq, src=sv)
    fb.op('JSLt', a=sq, b=gt, offset=done)  # an older go's commit
    wm = _global_map(fb, b, cx, bks.WAVE_GONE)
    gv = b.call('haxe.ds.ObjectMap.get', wm, fb.dyn(fac))
    fb.op('JNull', reg=gv, offset=u + 'n')
    gq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=gq, src=gv)
    fb.op('JSGte', a=gq, b=gt, offset=done)  # this member's wave of this go left already
    fb.label(u + 'n')
    ag = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=ag, a=t, b=sq)
    fb.op('JSLt', a=ag, b=b.const('f64', join), offset=done)  # the commit's own pass: the armies on the ring leave with it
    pk = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KS_ARR_PK), fb.dyn(be))
    fb.op('JNull', reg=pk, offset=done)
    pq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=pq, src=pk)
    b.call('haxe.ds.ObjectMap.set', wm, fb.dyn(fac), fb.dyn(sq))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.WAVE_PW), fb.dyn(fac), fb.dyn(pq))
    fb.label(done)


BC_ATB_REGEN = 523   # attribute Entity_HealthRegenPerDay_Flat (base life share regained per day while not fighting)
BC_ATB_ARMOR = 497   # attribute Entity_Armor_Flat


def _base_atb(fb, b, cx, be, atb):
    """f64 register: attribute `atb` of base `be` as Entity.getDailyLifeRegen reads it (ent.Object.getAtbVal(atb, null, owner)).
    The Landsraad resolution SpacingGuildRessources gives every main base +0.05 regen per day and +10 armor (REVERSING "Base
    death"): `BC_ATB_REGEN` > 0 reads that window (0 = none), whatever else grants regen."""
    gav = cx.fn('ent.Object.getAtbVal')
    gat = [a_.value for a_ in cx.code.types[gav.type.value].definition.args]
    r = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=r, src=b.const('f64', 0))
    gobj, gref, gfac = fb.reg(gat[0]), fb.reg(gat[2]), fb.reg(gat[3])
    fb.op('Mov', dst=gobj, src=be)
    fb.op('Null', dst=gref)
    fb.op('Mov', dst=gfac, src=b.call('ent.Entity.get_owner', be))
    fb.op('Call4', dst=r, fun=gav.findex.value, arg0=gobj, arg1=b.const('i32', atb), arg2=gref, arg3=gfac)
    return r


def _emit_airfield_step(cx, helpers, arg_types):
    """Standalone HL helper (0 regs in build_bk_campaign): `(fac, a, stg, orders, ctrl) -> i32`.
    0 = cannot shuttle / walk (Solari < 20, fighting, no slot, no airfield in range, or rejected Move),
    1 = stepped toward nearest own airfield circle, undeploying, bcaf-throttled, or already in Patrol(stg),
    2 = inside own airfield circle (`isInAirfieldRange`) + Solari >= 20, ready for `Patrol(stg)`."""
    fb = FB(cx, arg_types, cx.t('i32'))
    b = B(fb)
    fac, a, stg, orders, ctrl = 0, 1, 2, 3, 4
    ret, pold = fb.reg(cx.t('i32')), fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('Mov', dst=ret, src=b.const('i32', 0))
    fb.op('Null', dst=pold)
    fb.op('JNull', reg=fac, offset='as_d')
    fb.op('JNull', reg=a, offset='as_d')
    fb.op('JNull', reg=stg, offset='as_d')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=a)
    ds = b.call('ent.Entity.getDistTo', ae, stg)
    fb.op('JNull', reg=orders, offset='as_np')
    k, ix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    ad = fb.dyn(a)
    fb.op('Mov', dst=k, src=b.field(orders, 'length'))
    b.loop_head('as_ol')
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset='as_np')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    po = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, k), 'logic.ai.AIOrder', 'as_ol')
    pou = b.field(po, 'units')
    fb.op('JNull', reg=pou, offset='as_ol')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', pou, ad), offset='as_ol')
    fb.op('EnumIndex', dst=ix, value=b.field(po, 'type'))
    fb.op('JNotEq', a=ix, b=b.const('i32', PATROL), offset='as_ol')
    fb.op('JEq', a=b.call('logic.ai.AIOrder.getTarget', po), b=stg, offset='as_act')
    fb.op('Mov', dst=pold, src=po)
    fb.op('JAlways', offset='as_ol')
    fb.label('as_np')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)), b=b.const('f64', SHUTTLE_SOLARI), offset='as_d')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='as_d')
    fb.op('JFalse', cond=b.call('ent.Unit.canUndeploy', a), offset='as_ud')
    tu_fn = cx.fn('ent.Unit.tryUndeploy')
    ua, uo = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    ur = fb.reg(cx.code.types[tu_fn.type.value].definition.args[1].value)
    fb.op('Bool', dst=ua, value=False)
    fb.op('Ref', dst=ur, src=ua)
    fb.op('Call2', dst=uo, fun=tu_fn.findex.value, arg0=a, arg1=ur)
    fb.op('JAlways', offset='as_act')
    fb.label('as_ud')
    fb.op('JNull', reg=ctrl, offset='as_d')
    aio = b.field(ctrl, 'aiOrders')
    fb.op('JNull', reg=aio, offset='as_d')
    mns = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=mns, value=False)
    _slot_test(fb, b, cx, b.field(ae, 'posx'), b.field(ae, 'posy'), stg, mns, aio)
    fb.op('JTrue', cond=mns, offset='as_d')
    fb.op('JTrue', cond=b.call('ent.Entity.isInAirfieldRange', ae), offset='as_rdy')
    ga_ = cx.fn('ent.Faction.getAirfields')
    gnul = fb.reg(cx.code.types[ga_.type.value].definition.args[1].value)
    fb.op('Null', dst=gnul)
    afs0 = fb.reg(cx.code.types[ga_.type.value].definition.ret.value)
    fb.op('Call2', dst=afs0, fun=ga_.findex.value, arg0=fac, arg1=gnul)
    fb.op('JNull', reg=afs0, offset='as_d')
    afs = b.call('hl.types.ArrayObj.copy', b.cast(fb.dyn(afs0), 'hl.types.ArrayObj'))
    naf, bsd = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('f64'))
    fb.op('Null', dst=naf)
    fb.op('Mov', dst=bsd, src=ds)
    fb.op('JSLt', a=bsd, b=b.const('f64', SHUTTLE_MAXD), offset='as_ab')
    fb.op('Mov', dst=bsd, src=b.const('f64', SHUTTLE_MAXD))
    fb.label('as_ab')
    afi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=afi, src=b.const('i32', 0))
    b.loop_head('as_al')
    fb.op('JSGte', a=afi, b=b.field(afs, 'length'), offset='as_ad')
    afraw = b.call('hl.types.ArrayObj.getDyn', afs, afi)
    fb.op('Incr', dst=afi)
    afe = b.as_a(afraw, 'ent.Entity', 'as_al')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', afe), offset='as_al')
    afd = b.call('ent.Entity.getDistTo', ae, afe)
    fb.op('JSGte', a=afd, b=bsd, offset='as_al')
    fb.op('Mov', dst=bsd, src=afd)
    fb.op('Mov', dst=naf, src=afe)
    fb.op('JAlways', offset='as_al')
    fb.label('as_ad')
    fb.op('JNull', reg=naf, offset='as_d')
    _throttle(fb, b, cx, 'bcaf', a, BC_MOVE_T, 'as_act')
    fb.op('JNull', reg=pold, offset='as_ao')
    _take_army(fb, b, cx, pold, a)
    fb.label('as_ao')
    _move_to(fb, b, cx, a, b.field(naf, 'posx'), b.field(naf, 'posy'), fac, rejected='as_d')
    fb.label('as_act')
    fb.op('Mov', dst=ret, src=b.const('i32', 1))
    fb.op('JAlways', offset='as_d')
    fb.label('as_rdy')
    fb.op('Mov', dst=ret, src=b.const('i32', 2))
    fb.label('as_d')
    fb.op('Ret', ret=ret)
    return fb.build()


def _mu_stg_shuttle(fb, b, cx, helpers, fac, x, stg, orders, ctrl, muv, muhq, muap, snj, muix, skip, pat, route, new_ids=None):
    """Muster staging dispatch (`muster.py` `mu_st`):
    1) Skip armies already within BC_STAGE_AT of `stg`.
    2) Skip armies already in a live `Patrol(stg)` order so an in-progress Walk -> Shuttle -> Walk is never cancelled
       and restarted every BC_MOVE_T s (`build_free` has `patrol_ok=True`).
    3) Airlift / shuttle bypass: when dist(x, stg) >= SHUTTLE_MIN and `aimod_eta(fac, x, stg)` beats straight walking
       by > 1 s (or `ATB_TRUCE_NODRAIN` with no deep desert on the line), call `_emit_airfield_step(fac, x, stg, orders, ctrl)`:
       - `1`: stepped inside own airfield circle / undeploying / `bcaf`-throttled -> `skip` (no premature `Patrol`, no `bcmv` stamp);
       - `2`: inside airfield circle + Solari >= 20 -> throttle `bcmv` and jump to `pat` (`mu_pat`);
       - `0`: cannot shuttle -> throttle `bcmv` and fall through at `route` to `_route_move`."""
    af_step = _emit_airfield_step(cx, helpers, [fb.regs[r] for r in (fac, x, stg, orders, ctrl)])
    if new_ids is not None:
        new_ids.add(af_step)
    u = _uid('mss')
    fb.op('Mov', dst=muv, src=x)
    fb.op('Mov', dst=muhq, src=b.call('ent.Entity.getDistTo', muv, stg))
    fb.op('JSLte', a=muhq, b=b.const('f64', BC_STAGE_AT), offset=skip)
    fb.op('Mov', dst=snj, src=b.field(orders, 'length'))
    b.loop_head(u + 'o')
    fb.op('JSLte', a=snj, b=b.const('i32', 0), offset=u + 't')
    fb.op('Sub', dst=snj, a=snj, b=b.const('i32', 1))
    po = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, snj), 'logic.ai.AIOrder', u + 'o')
    pou = b.field(po, 'units')
    fb.op('JNull', reg=pou, offset=u + 'o')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', pou, fb.dyn(x)), offset=u + 'o')
    fb.op('EnumIndex', dst=muix, value=b.field(po, 'type'))
    fb.op('JNotEq', a=muix, b=b.const('i32', PATROL), offset=u + 'o')
    fb.op('JEq', a=b.call('logic.ai.AIOrder.getTarget', po), b=stg, offset=skip)
    fb.op('JAlways', offset=u + 'o')
    fb.label(u + 't')
    fb.op('Mov', dst=muix, src=b.const('i32', 0))  # 0 = route/walk, 2 = inside airfield circle + Solari >= 20 -> pat
    fb.op('JSLt', a=muhq, b=b.const('f64', SHUTTLE_MIN), offset=u + 'mv')
    fb.op('Call3', dst=muap, fun=helpers['eta'], arg0=fac, arg1=muv, arg2=stg)
    fb.op('SDiv', dst=muhq, a=muhq, b=b.const('f64', CONTEST_SPD))
    fb.op('Sub', dst=muhq, a=muhq, b=b.const('f64', 1))
    fb.op('JSLt', a=muap, b=muhq, offset=u + 'af')
    if 'ddline' in helpers:
        has = cx.fn('ent.Object.hasAttribute')
        ht = [a_.value for a_ in cx.code.types[has.type.value].definition.args]
        hobj, href, hfac = fb.reg(ht[0]), fb.reg(ht[2]), fb.reg(ht[3])
        fb.op('Mov', dst=hobj, src=fac)
        fb.op('Null', dst=href)
        fb.op('Null', dst=hfac)
        hres = fb.reg(cx.t('bool'))
        fb.op('Call4', dst=hres, fun=has.findex.value, arg0=hobj, arg1=b.const('i32', ATB_TRUCE_NODRAIN), arg2=href, arg3=hfac)
        fb.op('JFalse', cond=hres, offset=u + 'mv')
        fb.op('Call2', dst=hres, fun=helpers['ddline'], arg0=muv, arg1=stg)
        fb.op('JFalse', cond=hres, offset=u + 'af')
    fb.op('JAlways', offset=u + 'mv')
    fb.label(u + 'af')
    fb.op('CallN', dst=muix, fun=af_step, args=[fac, x, stg, orders, ctrl])
    fb.op('JEq', a=muix, b=b.const('i32', 1), offset=skip)
    fb.label(u + 'mv')
    _throttle(fb, b, cx, 'bcmv', x, BC_MOVE_T, skip)
    fb.op('JEq', a=muix, b=b.const('i32', 2), offset=pat)
    fb.label(route)


def _emit_fh_check(cx, helpers, arg_types, *, da_floor, da_k, solo_floor, go_pw_b):
    """Phase-2 foothold hold gate (own HL fn, 0 regs in build_bk_campaign).
    `(fac, st, be, stg, t, gt, gprs, dd, dg, bcet) -> i32`:
      0 = proceed to gather/strike (any stale FOOT_ANNEX / FOOT_SEEN / own FOOT_CLAIM cleared),
      1 = foothold just completed (`owner == fac`; maps cleared -> caller sets `glead = True`),
      2 = hold in `foothold` (throttled log emitted -> caller jumps to `mu_start`).
    Never stalls Phase 2 if ANY of: (a) `t - gt > BC_FH_MAX_T`, (b) `stg != null && dist(stg, be) <= BC_FH_STG_D`,
    (c) `gprs` or coalition `rsum` already holds `>= min(BC_FH_RING_PW, BC_FH_FLOOR_K * kfl)` (> 0),
    (d) `FOOT_ANNEX` is not actively occupied or besieged by `fac` (or running a non-Annex occupation like Liberate/Pillage),
    or (e) `GO_DUE - bcet <= t`."""
    fb = FB(cx, arg_types, cx.t('i32'))
    b = B(fb)
    fac, st, be, stg, t, gt, gprs, dd, dg, bcet = range(10)
    ret, fhe = fb.reg(cx.t('i32')), fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ret, src=b.const('i32', 0))
    fb.op('Null', dst=fhe)
    fb.op('JNull', reg=fac, offset='fh_d')
    fb.op('JNull', reg=be, offset='fh_d')
    fac_d, be_d = fb.dyn(fac), fb.dyn(be)
    m_fann, m_fseen, m_fcl = (_global_map(fb, b, cx, n_) for n_ in (bks.FOOT_ANNEX, bks.FOOT_SEEN, bks.FOOT_CLAIM))
    fhv = b.call('haxe.ds.ObjectMap.get', m_fann, fac_d)
    fb.op('JNull', reg=fhv, offset='fh_d')
    fhs = b.cast(fhv, 'ent.Structure')
    fb.op('JNull', reg=fhs, offset='fh_rm')
    fb.op('Mov', dst=fhe, src=fhs)
    fhe_d = fb.dyn(fhe)
    fb.op('JEq', a=b.call('ent.Entity.get_owner', fhe), b=fac, offset='fh_won')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', fhe), offset='fh_rm')
    fhg = b.field(fhs, 'siege')
    fb.op('JNull', reg=fhg, offset='fh_rm')
    # (d) Must be occupied or actively besieged by us (and if an action started, it must be Annex, never Liberate/Pillage).
    fb.op('JEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', fhg), b=fac, offset='fh_occ')
    fb.op('JNotEq', a=b.field(fhg, 'besiegingFaction'), b=fac, offset='fh_rm')
    fb.label('fh_occ')
    fb.op('JNull', reg=b.field(fhg, 'occupationAction'), offset='fh_cap')
    fhk = b.call('ent.comp.SiegeComponent.getOccupationActionKind', fhg)
    fb.op('JNull', reg=fhk, offset='fh_rm')
    fb.op('JNotEq', a=b.call('String.__compare', fhk, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='fh_rm')
    fb.label('fh_cap')
    # (a) Hard cap: never stall Phase 2 past BC_FH_MAX_T s after go time `gt`.
    el = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=el, a=t, b=gt)
    fb.op('JSGt', a=el, b=b.const('f64', BC_FH_MAX_T), offset='fh_rm')
    # (b) Already have a forward staging structure within BC_FH_STG_D of `be`.
    fb.op('JNull', reg=stg, offset='fh_ns')
    sge = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=sge, src=stg)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', sge, be), b=b.const('f64', BC_FH_STG_D), offset='fh_rm')
    fb.label('fh_ns')
    # (c) Ring (`gprs` or coalition `rsum`) already holds a ready strike force (>= 250k or >= 0.75 * kfl).
    zero = b.const('f64', 0)
    kda, hpq, kfl = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Sub', dst=kda, a=dd, b=dg)
    fb.op('JSGte', a=kda, b=b.const('f64', float(da_floor)), offset='fh_da')
    fb.op('Mov', dst=kda, src=b.const('f64', float(da_floor)))
    fb.label('fh_da')
    fb.op('Mov', dst=hpq, src=b.call('hxd.$Math.sqrt', b.call('ent.Entity.get_lifeRatio', be)))
    fb.op('Mul', dst=kfl, a=kda, b=b.const('f64', float(da_k)))
    fb.op('Mul', dst=kfl, a=kfl, b=hpq)
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bcsol'), fac_d)
    fb.op('JNull', reg=sv, offset='fh_fl')
    sb = fb.reg(cx.t('bool'))
    fb.op('SafeCast', dst=sb, src=sv)
    fb.op('JFalse', cond=sb, offset='fh_fl')
    fb.op('Mul', dst=el, a=hpq, b=b.const('f64', float(solo_floor)))
    fb.op('JSGte', a=kfl, b=el, offset='fh_fl')
    fb.op('Mov', dst=kfl, src=el)
    fb.label('fh_fl')
    fb.op('Mul', dst=kfl, a=kfl, b=b.const('f64', BC_FH_FLOOR_K))
    fb.op('JSLte', a=kfl, b=b.const('f64', BC_FH_RING_PW), offset='fh_rt')
    fb.op('Mov', dst=kfl, src=b.const('f64', BC_FH_RING_PW))
    fb.label('fh_rt')
    fb.op('JSLte', a=gprs, b=zero, offset='fh_rs')
    fb.op('JSGte', a=gprs, b=kfl, offset='fh_rm')
    fb.label('fh_rs')
    rsum = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rsum, src=zero)
    fb.op('JNull', reg=st, offset='fh_rsd')
    rfs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=rfs, offset='fh_rsd')
    m_pwb = _global_map(fb, b, cx, go_pw_b)
    m_pwt, m_pwn = _global_map(fb, b, cx, bks.GO_PW_T), _global_map(fb, b, cx, bks.GO_PW_NOW)
    rk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rk, src=b.const('i32', 0))
    b.loop_head('fh_rl')
    fb.op('JSGte', a=rk, b=b.field(rfs, 'length'), offset='fh_rsd')
    rfx = b.call('hl.types.ArrayObj.getDyn', rfs, rk)
    fb.op('Incr', dst=rk)
    bks.same_base(fb, b, cx, rfx, be, 'fh_rl')
    rpb = b.call('haxe.ds.ObjectMap.get', m_pwb, rfx)
    fb.op('JNull', reg=rpb, offset='fh_rpb')
    fb.op('JNotEq', a=rpb, b=be_d, offset='fh_rl')
    fb.label('fh_rpb')
    rpt = b.call('haxe.ds.ObjectMap.get', m_pwt, rfx)
    fb.op('JNull', reg=rpt, offset='fh_rl')
    fb.op('SafeCast', dst=el, src=rpt)
    fb.op('JSLt', a=el, b=gt, offset='fh_rl')
    fb.op('Sub', dst=el, a=t, b=el)
    fb.op('JSGt', a=el, b=b.const('f64', 2 * BC_T + 1), offset='fh_rl')
    rpn = b.call('haxe.ds.ObjectMap.get', m_pwn, rfx)
    fb.op('JNull', reg=rpn, offset='fh_rl')
    fb.op('SafeCast', dst=el, src=rpn)
    fb.op('Add', dst=rsum, a=rsum, b=el)
    fb.op('JAlways', offset='fh_rl')
    fb.label('fh_rsd')
    fb.op('JSLte', a=rsum, b=zero, offset='fh_due')
    fb.op('JSGte', a=rsum, b=kfl, offset='fh_rm')
    # (e) End hold when stack departure (`GO_DUE - bcet`) is due (ignore stale GO_DUE <= gt from a prior go).
    fb.label('fh_due')
    dhv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_DUE), be_d)
    fb.op('JNull', reg=dhv, offset='fh_stay')
    fb.op('JNull', reg=bcet, offset='fh_stay')
    dhw = b.call('haxe.ds.ObjectMap.get', bcet, fac_d)
    fb.op('JNull', reg=dhw, offset='fh_stay')
    dhq, dhr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=dhq, src=dhv)
    fb.op('JSLte', a=dhq, b=gt, offset='fh_stay')
    fb.op('SafeCast', dst=dhr, src=dhw)
    fb.op('Sub', dst=dhq, a=dhq, b=dhr)
    fb.op('JSLte', a=dhq, b=t, offset='fh_rm')
    fb.label('fh_stay')
    b.call('haxe.ds.ObjectMap.set', m_fseen, fhe_d, fb.dyn(t))
    fb.op('Mov', dst=ret, src=b.const('i32', 2))
    _throttle(fb, b, cx, 'bcfhl', fac_d, 30, 'fh_d')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'foothold'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', fhe)])
    fb.op('JAlways', offset='fh_d')
    fb.label('fh_won')
    fb.op('Mov', dst=ret, src=b.const('i32', 1))
    fb.label('fh_rm')
    b.call('haxe.ds.ObjectMap.remove', m_fann, fac_d)
    fb.op('JNull', reg=fhe, offset='fh_d')
    fhe_rm = fb.dyn(fhe)
    b.call('haxe.ds.ObjectMap.remove', m_fseen, fhe_rm)
    fcv = b.call('haxe.ds.ObjectMap.get', m_fcl, fhe_rm)
    fb.op('JNull', reg=fcv, offset='fh_d')
    fb.op('JNotEq', a=b.cast(fcv, 'ent.Faction'), b=fac, offset='fh_d')
    b.call('haxe.ds.ObjectMap.remove', m_fcl, fhe_rm)
    fb.label('fh_d')
    fb.op('Ret', ret=ret)
    return fb.build()


def _emit_orphan_occ(cx, helpers, arg_types):
    """Orphaned village occupation sweeper emitted as its own HashLink function (called from `muster.py` inside
    `build_bk_campaign`'s trap, adding 0 registers to `build_bk_campaign`). Keep this name non-`build_*` so
    `inject._trap_src()` stays attributed to `bkcamp.build_bk_campaign`.
    Args: `(fac, st, be, ld, vsm, ffv)` -> void.
    When direct `ArmySiege` (`sa=null`, e.g. `footgo`) wins militia on a village after `footcap` already switched `ffv`
    elsewhere (Had-Al'po bug: militia died with `occupationAction == null` and nothing ever started Annex / Liberate /
    Pillage), scan `st.villages` for any living non-`ffv` village not owned by `fac` with `siege.getOccupierFaction()
    == fac` and `siege.occupationAction == null`, and immediately start Annex -> Liberate (if enemy-owned) -> Pillage
    (skipping Pillage on a leader village during a village strike `vsm`), logging `footann` / `footalt`."""
    fb = FB(cx, arg_types, cx.t('void'))
    b = B(fb)
    fac, st, be, ld, vsm, ffv = 0, 1, 2, 3, 4, 5
    void = fb.reg(cx.t('void'))
    fb.op('JNull', reg=fac, offset='oo_d')
    fb.op('JNull', reg=st, offset='oo_d')
    vils = b.field(st, 'villages')
    fb.op('JNull', reg=vils, offset='oo_d')
    ffsoa = cx.fn('ent.comp.SiegeComponent.startOccupationAction')
    ffsat = [a_.value for a_ in cx.code.types[ffsoa.type.value].definition.args]
    fffr = fb.reg(ffsat[3])
    fb.op('Null', dst=fffr)
    ffer = fb.reg(cx.code.types[ffsoa.type.value].definition.ret.value)
    sa = fb.reg(cx.t('String'))
    fb.op('Null', dst=sa)
    no_b, ok_b = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=no_b, value=False)
    fb.op('Bool', dst=ok_b, value=True)
    ove = fb.reg(cx.t('ent.Entity'))
    fcm = _global_map(fb, b, cx, bks.FOOT_CLAIM)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('oo_l')
    fb.op('JSGte', a=k, b=b.field(vils, 'length'), offset='oo_d')
    ovs = b.cast(b.call('hl.types.ArrayObj.getDyn', vils, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=ovs, offset='oo_l')
    fb.op('Mov', dst=ove, src=ovs)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ove), offset='oo_l')
    fb.op('JEq', a=ove, b=ffv, offset='oo_l')  # ffv was just handled above ff_d
    own = b.call('ent.Entity.get_owner', ove)
    fb.op('JEq', a=own, b=fac, offset='oo_l')
    sg = b.field(ovs, 'siege')
    fb.op('JNull', reg=sg, offset='oo_l')
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), b=fac, offset='oo_l')
    fb.op('JNotNull', reg=b.field(sg, 'occupationAction'), offset='oo_l')
    fb.op('Call4', dst=ffer, fun=ffsoa.findex.value, arg0=sg, arg1=fb.string('Annex'), arg2=fac, arg3=fffr)
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'footann'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', ove), ('r', ffer)])
    fb.op('JNotNull', reg=b.field(sg, 'occupationAction'), offset='oo_l')
    fb.op('JNull', reg=own, offset='oo_pil')
    fb.op('Mov', dst=sa, src=fb.string('Liberate'))
    fb.op('Call4', dst=ffer, fun=ffsoa.findex.value, arg0=sg, arg1=sa, arg2=fac, arg3=fffr)
    fb.op('JNotNull', reg=b.field(sg, 'occupationAction'), offset='oo_alt')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'footalt'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', ove), ('sa', sa), ('ok', no_b), ('r', ffer)])
    fb.label('oo_pil')
    # strike pass (`vsm`): never Pillage a leader village (keeps ownership & workshop; Liberate ran above)
    fb.op('JFalse', cond=vsm, offset='oo_pgo')
    fb.op('JEq', a=ove, b=be, offset='oo_l')
    fb.op('JNull', reg=own, offset='oo_pgo')
    fb.op('JEq', a=own, b=ld, offset='oo_l')
    fb.label('oo_pgo')
    fb.op('Mov', dst=sa, src=fb.string('Pillage'))
    fb.op('Call4', dst=ffer, fun=ffsoa.findex.value, arg0=sg, arg1=sa, arg2=fac, arg3=fffr)
    fb.op('JNotNull', reg=b.field(sg, 'occupationAction'), offset='oo_alt')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'footalt'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', ove), ('sa', sa), ('ok', no_b), ('r', ffer)])
    fb.op('JAlways', offset='oo_l')
    fb.label('oo_alt')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'footalt'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', ove), ('sa', sa), ('ok', ok_b), ('r', ffer)])
    fcv = b.call('haxe.ds.ObjectMap.get', fcm, fb.dyn(ove))
    fb.op('JNull', reg=fcv, offset='oo_l')
    fb.op('JNotEq', a=b.cast(fcv, 'ent.Faction'), b=fac, offset='oo_l')
    b.call('haxe.ds.ObjectMap.remove', fcm, fb.dyn(ove))
    fb.op('JAlways', offset='oo_l')
    fb.label('oo_d')
    fb.op('Ret', ret=void)
    return fb.build()


def _sweep_orphan_occ(fb, cx, helpers, fac, st, be, ld, vsm, ffv, new_ids=None, *, void=None):
    """Emit `_emit_orphan_occ` (cached in `helpers`), register it in `new_ids`, and call it (`ffv=None` sweeps all villages)."""
    if ffv is None:
        ffv = fb.reg(cx.t('ent.Entity'))
        fb.op('Null', dst=ffv)
    fid = helpers.get('_orphan_occ')
    if fid is None:
        fid = _emit_orphan_occ(cx, helpers, [fb.regs[r] for r in (fac, st, be, ld, vsm, ffv)])
        helpers['_orphan_occ'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    dst = fb.reg(cx.t('void')) if void is None else void
    fb.op('CallN', dst=dst, fun=fid, args=[fac, st, be, ld, vsm, ffv])
    return fid
