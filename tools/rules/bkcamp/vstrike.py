"""Base-kill campaign section: the coalition village strike, the denial of a leader whose base is not being attacked.

Why (killplan 20261218-112940, the first normal-start match, Atreides won by Hegemony g6881): from g5270 Harkonnen, Fremen and Smugglers
held level 1 (disrupt / deny villages) against Atreides for 1600 s and took none of its 13-15 villages. Each member judged a village
alone: the strat press (`bkpress`) counted only its own spare, supply-gated armies (best ratio 20-83 %, once 112 %, against a bar of 1.2),
the partners' power was posted, never brought; the muster's capture ran toward the base and ended `footx` why 5 on every pass (`pb`
150-600k free against `pn` 500-1000k: Atreides' one stack, 520-870k with its cover and militia, counted whole at every village it can reach);
every raid was refused `weak` (M 22-480k against H 520-1200k). Together the three held 1.1-1.3M. Nothing ever put them on one village.
User 2026-12-18: "when someone is leading hegemony we also can take that faction's territories ... but i dont want the patch to prevent
attacking base ... gathering and waiting on enemy territory is usually inefficient, most players have big stacks (all units) and just plow
through, annexing or pushing base".

What: a level-1 member (kill rejected: no base strike runs, none is ever blocked; a level-2 member enters only through `vs_l2` below, level 0 never) runs the
muster's attrition capture (`muster.py`: pack at the gathering point, one siege, Annex, else Liberate; V is never pillaged) with ONE village of
the leader's as the reference point, the same one for every member: V = the leader's attackable village (not deep desert) with the smallest
distance to our no-drain land (`aimod_ndland`) / (1 + HEG_PREF x `aimod_vheg`: a special region's level, a working Crafts Workshop; a
capture cuts the leader's `ControlledRegions` level once, GENERAL "village Hegemony"). The first member to run sets map `bcvsv` (leader ->
V); the others read it, so the coalition converges on one village. V is kept until it is lost, unattackable, or VS_STALE_T s old with no
pack launched on it (then the next best, the old one skipped once). Like capture mode, the muster takes V itself, a village within
BC_FOOT_NEAR of it, or any step nearer V than our staging inside the stack's supply reach (`_village_leg`): the chain walks on.

What differs from capture mode / the plan's attrition capture (muster.py `vsm`):
- the whole stack, no send cap (`ffcap`) and no BC_ATT_R radius: the power test and the walk's supply gate are the only limits;
- the power test of V counts the coalition: every member posts the free power it could bring (`bcvsf`) and, at its gathering point, the power
  gathered (`bcvsg`); a member's test and its pack's launch add the other members' fresh posts for the same V (partners at war with
  the leader, not with us), against K x (the leader's armies in reach / `owner_pw`, the turret cover at V, a militia), K = BK_PRESS 1.2 (the
  bar the strat press judges a leader village at; BC_FF_K 1.5 stays for every other candidate). A member's launch (`bcffgo`, 180 s) is every
  partner's launch: its pack sends too, so the stacks arrive within their walk difference of each other;
- V is no other member's claim (the claim exclusivity is off for V), no Annex-cost test (the capture's Annex falls back to Liberate, then
  Pillage when the Authority is short; Annex and Liberate both cut the leader's village), and the raids hold off it (`bcffc`).
Candidates other than V (`vs_open`, `vs_rank`; 164535): V is the coalition's first target, not the only one. A neutral village, a village of the leader or the running
capture needs no direction toward V (the muster's `ng` gate) and, with V refused on power, ranks by its Hegemony weight: a village the stack beats now is taken.
Not touched: the base campaign (level >= 1 plan members at level 2 run their own phases; this section ends the pass for them before it
starts), the strat press and raid (they keep the armies this section leaves unclaimed), the denial / chain / reach readings (skipped under
`cpm`, as in capture mode).

Arrival sync (`vs_walk`, `vs_launch`, `vs_shift`): each member's counted armies post their longest walk to V and the launch test posts the longest one of the
gathered packs (`bcvsd`); a member's own launch is the coalition's `bcffgo` plus the difference, so the packs land together (the gathering points lay
140-290 from V). Level 2, phase 0 (`vs_l2`): a member whose foothold pick ended with no village while the entry bar is unmet re-enters the pass as a
striker for V; never when the muster can start, never while the chain waits on Authority. Strat press and raid (`vs_yield`): a member of the strike
(its membership stamp `bcvsm`, posted first in every strike pass) presses no leader village but V (the pick and the keep), so the factions never split
their armies over two; except a village the member's own spare power alone beats at the bar V is judged at (a sure capture needs no partner and cuts the
leader's Hegemony as V would, 125938 Smugglers' Tuoin: M 715k against H 322k, dropped 10 s after the pick for Sadram, hw 0, H 627-800k).
Partner credit: free power (`bcvsf`) before the coalition's launch, the power its muster holds claimed (`bcvsc`, `vs_held`) once the launch is out (`vs_power`; 125938 Fremen's free 366-628k carried Smugglers' lone siege).
Launch: the packs arrive together within their walk difference (the sync above); no pack waits at V's ring for a partner (user: gathering and waiting on
enemy ground is inefficient), a pack strong enough alone goes alone, and one ForcePeace (Atreides, 100 Influence, one faction) then ends one member's
siege, not the strike (125938: Smugglers sieged Sadram alone g7015-7055, `footalt` Success, ForcePeace g7060, 650 Influence left for six more).

One besieger (`vs_back`, the V keep in `_emit_vstrike`): a structure has one besieging faction, so a partner's siege of V is the strike's siege; our members back it with a direct ArmySiege within
BC_DR_AT (no AIOrder: vanilla's w 7 cancel does not apply; they fight V's defenders and conquer when the besieger's armies are gone) and V's clock restarts while a partner or we besiege it.

Log `bcamp` act `vstrike` (f, vd, tf, tgt V, hw its Hegemony weight), once per VS_LOG_T s per faction; the capture logs the usual `footx` /
`footcap` (with `tu` the turret cover and `jc` the partners' credit) / `footgo` / `footann` rows."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_target
from rules import bkstate as bks
from rules.bkcamp.shared import *  # noqa: F401,F403
from rules.bkcamp.go import BC_KS_SPD_MAX, BC_KS_SPD_MIN

VS_STALE_T = 600     # s the strike village holds with no pack launched on it before the next best replaces it
VS_FRESH = 4 * BC_T  # s a member's post counts (the muster posts every pass, BC_T)
VS_LOG_T = 30        # s between `vstrike` rows per faction
VS_ARR_T = 45        # s: a partner's army walking to V counts as the strike's power when it arrives within this walk (`vs_held`)


def vs_post(fb, b, cx, fac, ve, t, kind, val):
    """Member `fac` posts `val` (an f64 register) as its power for the strike on village `ve` (kind: bkstate.VS_FREE / VS_GATH)."""
    mv, mvv, mvt = kind
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, mv), fb.dyn(fac), fb.dyn(val))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, mvv), fb.dyn(fac), fb.dyn(ve))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, mvt), fb.dyn(fac), fb.dyn(t))


def vs_credit(fb, b, cx, st, t, fac, ve, kind, dst, wmx=None, late=None):
    """dst (f64 register) = the sum of the other members' fresh posts (`kind`) for village `ve`: factions at war with the leader that are
    not at war with `fac`, posted for this very village within VS_FRESH s. 0 when none. `wmx` (an f64 register): also raised to the longest
    walk (`vs_walk`) of those partners that posted power (the arrival sync reads it). `late` = (a bool register, a post kind): when the
    bool is true the sum reads that kind instead (the coalition's launch is out: `vs_power`)."""
    u = _uid('vsc')
    mv, mvv, mvt = (_global_map(fb, b, cx, n) for n in kind)
    if late is not None:
        fb.op('JFalse', cond=late[0], offset=u + 'k')
        for r_, n_ in zip((mv, mvv, mvt), late[1]):
            fb.op('Mov', dst=r_, src=_global_map(fb, b, cx, n_))
        fb.label(u + 'k')
    fb.op('Mov', dst=dst, src=b.const('f64', 0))
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset=u + 'd')
    k, q = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset=u + 'd')
    g = b.cast(b.call('hl.types.ArrayObj.getDyn', fs, k), 'ent.Faction')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=g, offset=u + 'l')
    fb.op('JEq', a=g, b=fac, offset=u + 'l')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, g), offset=u + 'l')  # a partner, not a rival
    gv = b.call('haxe.ds.ObjectMap.get', mvv, fb.dyn(g))
    fb.op('JNull', reg=gv, offset=u + 'l')
    fb.op('JNotEq', a=b.cast(gv, 'ent.Entity'), b=ve, offset=u + 'l')
    age = _age(fb, b, cx, mvt, g, t, u + 'l')
    fb.op('JSGt', a=age, b=b.const('f64', VS_FRESH), offset=u + 'l')
    _map_val(fb, b, cx, mv, g, u + 'l', dst=q)
    fb.op('Add', dst=dst, a=dst, b=q)
    if wmx is not None:
        fb.op('JSLte', a=q, b=b.const('f64', 0), offset=u + 'l')  # posted no power: its walk is an old pass's
        _map_val(fb, b, cx, _global_map(fb, b, cx, bks.VS_WALK[0]), g, u + 'l', dst=q)
        fb.op('JSLte', a=q, b=wmx, offset=u + 'l')
        fb.op('Mov', dst=wmx, src=q)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')


def _emit_vstrike(fb, b, cx, helpers, fac, st, t, ld, be, lo, cpm, npc, vsm, done, no):
    """Level-1 pass of `build_bk_campaign`: sets `ld` (the leader), `be` (the strike village V), `lo`, `cpm`, `npc` and `vsm` and jumps to
    `done` (the campaign's own base binding is skipped), or jumps to `no` (this pass has no strike: the plan's own attrition capture runs).
    Fixed labels `vsx_*` (emitted once; the smoke test starts at `vsx_s`)."""
    u = 'vsx_'
    fb.label(u + 's')
    ldn = _bk_target(fb, b, cx, fac, no)  # level >= 1 (the caller sends level 1 only): the faction's own leader
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, ldn), offset=no)
    fb.op('JSLt', a=b.field(b.call('ent.Faction.getVillages', fac), 'length'), b=b.const('i32', EARLY_VILLAGES), offset=no)
    vm, vtm = _global_map(fb, b, cx, bks.VS_VIL), _global_map(fb, b, cx, bks.VS_VIL_T)
    cur, skip, ce = (fb.reg(cx.t('ent.Entity')) for _ in range(3))
    fb.op('Null', dst=cur)
    fb.op('Null', dst=skip)
    cv = b.call('haxe.ds.ObjectMap.get', vm, fb.dyn(ldn))
    fb.op('JNull', reg=cv, offset=u + 'pk')
    fb.op('SafeCast', dst=cur, src=cv)
    fb.op('JNull', reg=cur, offset=u + 'pk')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', cur), b=ldn, offset=u + 'pk')  # lost (or Liberated): the next one
    fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', cur, fac), offset=u + 'pk')
    # a live siege of V by us or by a partner (at war with the leader, not with us) keeps V and restarts its clock: a structure has one besieging
    # faction (REVERSING "Siege of a main base"), so the strike's siege is somebody's, whoever's order or pack it is, and the others back it
    # (muster fs loop, `vs_back`); a stale clock must not swap V under the one siege that runs (140258 Hay-ur: Smugglers' Liberate began g6889,
    # no `bcffgo` for V, so the clock counted a siege nobody launched)
    vsg = b.field(b.cast(cur, 'ent.Structure'), 'siege')
    fb.op('JNull', reg=vsg, offset=u + 'ns')
    bf = b.field(vsg, 'besiegingFaction')
    fb.op('JNull', reg=bf, offset=u + 'ns')
    fb.op('JEq', a=bf, b=fac, offset=u + 'ls')
    fb.op('JEq', a=bf, b=ldn, offset=u + 'ns')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, bf, ldn), offset=u + 'ns')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, bf), offset=u + 'ns')
    fb.label(u + 'ls')
    b.call('haxe.ds.ObjectMap.set', vtm, fb.dyn(ldn), fb.dyn(t))
    fb.op('JAlways', offset=u + 'use')
    fb.label(u + 'ns')
    pgo = _age(fb, b, cx, vtm, ldn, t, u + 'use')
    fb.op('JSLt', a=pgo, b=b.const('f64', VS_STALE_T), offset=u + 'use')
    # held VS_STALE_T s: a pack launched on it within that time keeps it, else the next best (this one skipped)
    lga = _age(fb, b, cx, _global_map(fb, b, cx, bks.FOOT_GO), cur, t, u + 'sk')
    fb.op('JSLt', a=lga, b=b.const('f64', VS_STALE_T), offset=u + 'use')
    fb.label(u + 'sk')
    fb.op('Mov', dst=skip, src=cur)
    fb.label(u + 'pk')
    vl = b.field(st, 'villages')
    fb.op('JNull', reg=vl, offset=no)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    bkey, key, vhw = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Mov', dst=bkey, src=b.const('f64', 1 << 20))
    best = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=best)
    b.loop_head(u + 'vl')
    fb.op('JSGte', a=k, b=b.field(vl, 'length'), offset=u + 'vd')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', vl, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=s, offset=u + 'vl')
    fb.op('Mov', dst=ce, src=s)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ce), b=ldn, offset=u + 'vl')  # the leader's villages only
    fb.op('JEq', a=ce, b=skip, offset=u + 'vl')
    vz = b.call('ent.Entity.get_zone', ce)
    fb.op('JNull', reg=vz, offset=u + 'vl')
    fb.op('JTrue', cond=b.call('ent.Zone.isDeepDesert', vz), offset=u + 'vl')
    fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', ce, fac), offset=u + 'vl')
    fb.op('Call2', dst=key, fun=helpers['ndland'], arg0=fac, arg1=ce)
    fb.op('Call1', dst=vhw, fun=helpers['vheg'], arg0=s)
    fb.op('Mul', dst=vhw, a=vhw, b=_ratio(fb, b, HEG_PREF))
    fb.op('Add', dst=vhw, a=vhw, b=b.const('f64', 1))
    fb.op('SDiv', dst=key, a=key, b=vhw)
    fb.op('JSGte', a=key, b=bkey, offset=u + 'vl')
    fb.op('Mov', dst=bkey, src=key)
    fb.op('Mov', dst=best, src=ce)
    fb.op('JAlways', offset=u + 'vl')
    fb.label(u + 'vd')
    fb.op('JNull', reg=best, offset=no)
    fb.op('Mov', dst=cur, src=best)
    b.call('haxe.ds.ObjectMap.set', vm, fb.dyn(ldn), fb.dyn(cur))
    b.call('haxe.ds.ObjectMap.set', vtm, fb.dyn(ldn), fb.dyn(t))
    # the capture's reference point: V, its owner, attrition only, no base binding, never at peace (the leader is at war with us)
    fb.label(u + 'use')
    fb.op('Mov', dst=be, src=cur)
    fb.op('Mov', dst=ld, src=ldn)
    fb.op('Bool', dst=lo, value=True)
    fb.op('Bool', dst=cpm, value=True)
    fb.op('Bool', dst=npc, value=False)
    fb.op('Bool', dst=vsm, value=True)
    # the strike's membership, first thing in the pass (before the scan and its power post): the press and raid read it (`vs_yield`). The
    # power post (`bcvsf`) is written only by a pass that tests V, so it lapsed (VS_FRESH 20 s) in the passes that end earlier (`footx` why 1,
    # a partner's siege backed): the press then picked a village other than V and dropped it 10 s later (125938 Smugglers g6870 / g6940)
    mm, mmt = (_global_map(fb, b, cx, n) for n in bks.VS_MEM)
    b.call('haxe.ds.ObjectMap.set', mm, fb.dyn(fac), fb.dyn(cur))
    b.call('haxe.ds.ObjectMap.set', mmt, fb.dyn(fac), fb.dyn(t))
    _throttle(fb, b, cx, 'bcvsl', fac, VS_LOG_T, u + 'lg')
    hw = fb.reg(cx.t('f64'))
    fb.op('Call1', dst=hw, fun=helpers['vheg'], arg0=b.cast(cur, 'ent.Structure'))
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'vstrike'),
                                          ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('hw', hw)])
    fb.label(u + 'lg')
    fb.op('JAlways', offset=done)


def vs_if(fb, vsm, x, y, target=None, mov=None):
    """In a village strike (`vsm`), when entity x is the strike village y: jump to `target`, or do `mov` = (dst, src) and fall on."""
    skip = _uid('vsi')
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('JNotEq', a=x, b=y, offset=skip)
    if target is not None:
        fb.op('JAlways', offset=target)
    else:
        fb.op('Mov', dst=mov[0], src=mov[1])
    fb.label(skip)


def vs_open(fb, b, vsm, ffc, ld, ocap, oce, yes):
    """Muster candidate loop (the direction gate: a village beyond BC_FOOT_NEAR of `be` must be nearer `be` than our staging): in a village strike
    (`vsm`) jump to `yes` (the foothold's reach test) for a neutral village, a village of the leader `ld` and the running capture (`ocap`, `oce`),
    whatever their direction from V. V is only the coalition's first target: a village the stack beats now is Hegemony taken from the race and
    stays a candidate when V is refused on power (164535: Eyno, neutral, special region, worth 1800 against V's 800, was a candidate of all three
    trailers, but `ng` dropped it while the staging lay nearer V; the 16-army ring at it went to O-waz `footx` why 5 and Atreides annexed it
    2 s later, g6837; Fremen's running Sablat capture, `footgo` K 648k against H 295k, was dropped for Mimwahad the same way, g5500-5515).
    The pick still ranks V first when its power test passes (`vs_rank`), and the running capture is kept as before."""
    skip = _uid('vso')
    fb.op('JFalse', cond=vsm, offset=skip)
    o = b.call('ent.Entity.get_owner', ffc)
    fb.op('JNull', reg=o, offset=yes)
    fb.op('JEq', a=o, b=ld, offset=yes)
    fb.op('JFalse', cond=ocap, offset=skip)
    fb.op('JEq', a=ffc, b=oce, offset=yes)
    fb.label(skip)


def vs_rank(fb, b, cx, helpers, vsm, ffc, ffs, ld, be, ffdb, ffq):
    """Muster candidate loop, strike pass: a neutral village or a village of the leader other than V ranks by its Hegemony weight
    (1 / (1 + HEG_PREF x `aimod_vheg`), the distance to V as the tie), after V (-1) and before every step / foothold of the plain ranking:
    the stack that cannot beat V takes the village it can, the special-region one first (`vs_open`)."""
    skip = _uid('vsk')
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('JEq', a=ffc, b=be, offset=skip)
    o = b.call('ent.Entity.get_owner', ffc)
    fb.op('JNull', reg=o, offset=skip + 'o')
    fb.op('JNotEq', a=o, b=ld, offset=skip)
    fb.label(skip + 'o')
    fb.op('Call1', dst=ffq, fun=helpers['vheg'], arg0=ffs)
    fb.op('Mul', dst=ffq, a=ffq, b=_ratio(fb, b, HEG_PREF))
    fb.op('Add', dst=ffq, a=ffq, b=b.const('f64', 1))
    fb.op('SDiv', dst=ffq, a=b.const('f64', 1), b=ffq)
    tie = fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=tie, a=ffdb, b=b.const('f64', 1000000))
    fb.op('Add', dst=ffq, a=ffq, b=tie)
    fb.label(skip)


def vs_back(fb, b, cx, fac, vsm, x, fsv, n, nxt):
    """Muster, backing a partner's siege of the leader's village `fsv` (the fs loop; the pick ended `footx` why 1), army `x`: in a village strike
    (`vsm`) an army within BC_DR_AT of it gets ArmySiege on it at the capture's cadence (idle: BC_DR_T, busy: BC_DR_BUSY_T) and the muster's
    loop goes on at `nxt`; `n` (i32 register) counts it as sent. Outside a strike, and farther out, nothing here: the walk to the ring follows.
    Why: a structure has one besieging faction (REVERSING "Siege of a main base"; vanilla cancels a second faction's siege order at once, `tcan`
    w 7, 140258 Fremen's Liberate of Hay-ur g6890.6), but a direct ArmySiege is no order: it attacks the village's defenders (an army that
    attacks the owner enters `besiegers`), conquers only while its faction is the besieging one, and does so as soon as the first besieger's
    armies are gone (REVERSING "ArmySiege ends"). So the backer fights V's defenders with the besieger and steps in when it falls, instead of
    standing at the ring on enemy ground losing supply (user: gathering and waiting on enemy territory is inefficient)."""
    skip = _uid('vsb')
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', x, fsv), b=b.const('f64', BC_DR_AT), offset=skip)
    fb.op('JNull', reg=b.call('ent.Entity.getActionDesc', x), offset=skip + 'i')  # idle: now; busy: every BC_DR_BUSY_T
    _throttle(fb, b, cx, 'bcffb', x, BC_DR_BUSY_T, nxt)
    fb.label(skip + 'i')
    _throttle(fb, b, cx, 'bcffs', x, BC_DR_T, nxt)
    e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=e, src=x)
    _do_on(fb, b, cx, e, 'ArmySiege', fsv, fac)
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset=nxt)
    fb.label(skip)


def vs_turret(fb, b, cx, helpers, fac, tgt, ffh, fftu):
    """ffh += the turret cover at `tgt` (`aimod_cover`: the turrets / guns of the factions at war with `fac` within COVER_R of it, the village's
    own included, fog applied); fftu = that cover. Killplan 20261218-112940: Harkonnen's foothold on Haddad passed P 444219 vs H 233980 with no
    turret term and lost 14 units to Atreides' five MissileBatteries and its militia; `hunt` reads the same cover as `T`."""
    ne, na, nf = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('hl.types.ArrayObj')), fb.reg(cx.t('bool'))
    fb.op('Null', dst=ne)
    fb.op('Null', dst=na)
    fb.op('Bool', dst=nf, value=False)
    fb.op('CallN', dst=fftu, fun=helpers['cover'], args=[fac, tgt, ne, nf, na])
    fb.op('Add', dst=ffh, a=ffh, b=fftu)


def vs_power(fb, b, cx, st, t, fac, vsm, tgt, be, ffh, ffq, ffp, ffjc):
    """The power test of the strike village (`tgt` = `be`): the bar is BK_PRESS x ffh (the bar the strat press judges a leader village at), ours
    is posted, and the partners' fresh posts for the same village join ffp (ffjc = their sum). Before the coalition's launch (`bcffgo` for
    V, BC_FF_GO_T) a partner's credit is its free power (`bcvsf`: the formation, the packs gather on our own land and the launch itself needs
    gathered power); once the launch is out it is the power its muster holds claimed for V (`bcvsc`, `vs_held`: gathering, walking or
    besieging), never the free post: 125938 Smugglers sieged Sadram alone g7015-7055 on Fremen's free 366-628k (`jc`) while its pack was
    n 1 / 0 (the rest refilling at home, `stay` refill; the pack retreated at K 143k) and Atreides ended it with one ForcePeace."""
    skip = _uid('vsp')
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('JNotEq', a=tgt, b=be, offset=skip)
    fb.op('Mul', dst=ffq, a=ffh, b=_ratio(fb, b, BK_PRESS))
    vs_post(fb, b, cx, fac, tgt, t, bks.VS_FREE, ffp)
    lau = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=lau, value=False)
    ga = _age(fb, b, cx, _global_map(fb, b, cx, bks.FOOT_GO), tgt, t, skip + 'l')
    fb.op('JSGt', a=ga, b=b.const('f64', BC_FF_GO_T), offset=skip + 'l')
    fb.op('Bool', dst=lau, value=True)
    fb.label(skip + 'l')
    vs_credit(fb, b, cx, st, t, fac, tgt, bks.VS_FREE, ffjc, late=(lau, bks.VS_CMT))
    fb.op('Add', dst=ffp, a=ffp, b=ffjc)
    fb.label(skip)


def vs_held(fb, b, cx, fac, vsm, ffv, be, t, my, mlen, pw):
    """After the muster's claim loop: post the member's power AT the strike village as its committed power (`bcvsc`, read by `vs_power` once the
    launch is out): the power of its armies within BC_DR_AT of V (besieging it or in its ring) and of those walking to it that arrive within
    VS_ARR_T s (`_walk_s`). Not the power the muster holds claimed: 144005 Mimha g7265-7300 Smugglers sieged alone at 0.33x the bar (`footsg`
    P 209k vs H 624k) on the credit of Harkonnen and Fremen, whose claimed armies (`footsg` n 0) were mustering at their own villages; Lardah
    g6905-7055 the pack retreated one army group after another (`retreat trespass`, `disengage`, `ownrel retreat`) on power that never came."""
    skip = _uid('vsh')
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('JNull', reg=ffv, offset=skip)
    fb.op('JNotEq', a=ffv, b=be, offset=skip)
    sj, sm, sw = fb.reg(cx.t('i32')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sm, src=b.const('f64', 0))
    sa = _army_loop(fb, b, my, mlen, sj, skip + 'l', skip + 'd')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', sa, ffv), b=b.const('f64', BC_DR_AT), offset=skip + 'y')
    _walk_s(fb, b, cx, sa, ffv, sw)
    fb.op('JSGt', a=sw, b=b.const('f64', VS_ARR_T), offset=skip + 'l')
    fb.label(skip + 'y')
    fb.op('Call1', dst=sw, fun=pw, arg0=sa)
    fb.op('Add', dst=sm, a=sm, b=sw)
    fb.op('JAlways', offset=skip + 'l')
    fb.label(skip + 'd')
    vs_post(fb, b, cx, fac, ffv, t, bks.VS_CMT, sm)
    fb.label(skip)


def vs_need(fb, b, vsm, ffv, be, ffh, ffcap, ffneed):
    """The pick's send cap and launch need in a strike: no cap (the whole stack goes, user: plow through with all units), BK_PRESS x ffh for V."""
    skip = _uid('vsn')
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('Mov', dst=ffcap, src=b.const('f64', 1 << 30))
    fb.op('JNotEq', a=ffv, b=be, offset=skip)
    fb.op('Mul', dst=ffneed, a=ffh, b=_ratio(fb, b, BK_PRESS))
    fb.label(skip)


def vs_launch(fb, b, cx, helpers, st, t, fac, vsm, ffv, be, ffgk, ffneed, dst):
    """dst = the power the pack's launch test reads: ours gathered, plus (strike village) the partners' fresh gathered posts; ours is posted. The
    launch (`bcffgo`, per village) is then every partner's: their packs send too. Also posts the arrival sync's reading: map `bcvsd` village =
    the longest walk (`vs_walk`) among the gathered packs, ours and the partners' (`vs_shift` turns it into each member's wait)."""
    skip = _uid('vsl')
    gc, wd = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dst, src=ffgk)
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('JNotEq', a=ffv, b=be, offset=skip)
    vs_post(fb, b, cx, fac, ffv, t, bks.VS_GATH, ffgk)
    fb.op('Mov', dst=wd, src=b.const('f64', 0))
    fb.op('JSLte', a=ffgk, b=b.const('f64', 0), offset=skip + 'w')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.VS_WALK[0]), fac, skip + 'w', dst=wd)
    fb.label(skip + 'w')
    vs_credit(fb, b, cx, st, t, fac, ffv, bks.VS_GATH, gc, wmx=wd)
    fb.op('Add', dst=dst, a=dst, b=gc)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.VS_DLY), fb.dyn(ffv), fb.dyn(wd))
    # `vswait` (f, tgt V, K ours gathered, gc the partners' fresh gathered posts, need, wd the longest walk): once per VS_LOG_T s per faction while
    # the pack's launch test runs: the gap between the power test's pooled free power (`footcap` P) and the gathered power that opens the launch.
    # 153731 g5930-5990: Harkonnen and Atreides stood 8-10 armies each at Eyno (`footsg` ni) on P 1.03-1.06M against a bar of 0.97M for 60+ s with
    # no `footgo` and no row naming the shortfall
    _throttle(fb, b, cx, 'bcvsw2', fac, VS_LOG_T, skip)
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'vswait'), ('tgt', ffv),
                                          ('K', ffgk), ('gc', gc), ('need', ffneed), ('wd', wd)])
    fb.label(skip)


def _walk_s(fb, b, cx, a, ve, w):
    """w (f64 register) = army `a`'s walk to village `ve` in s: its distance less BC_AT_RING over its own speed, clamped as the go's walk times
    are (`go.py` BC_KS_SPD_MIN / MAX x CONTEST_SPD; no reading: the plan's speed). Straight distance, vanilla's ArmySiege walk."""
    u = _uid('vwk')
    q = fb.reg(cx.t('f64'))
    ref = fb.reg(cx.code.types[cx.fn('ent.Unit.getSpeed').type.value].definition.args[1].value)
    fb.op('Null', dst=ref)
    fb.op('Mov', dst=q, src=b.call('ent.Unit.getSpeed', a, ref))
    fb.op('JSGte', a=q, b=b.const('f64', CONTEST_SPD * BC_KS_SPD_MIN), offset=u + 'a')
    fb.op('Mov', dst=q, src=b.const('f64', CONTEST_SPD))  # no reading (a stuck army): the plan's speed
    fb.label(u + 'a')
    fb.op('JSLte', a=q, b=b.const('f64', CONTEST_SPD * BC_KS_SPD_MAX), offset=u + 'b')
    fb.op('Mov', dst=q, src=b.const('f64', CONTEST_SPD * BC_KS_SPD_MAX))
    fb.label(u + 'b')
    fb.op('Mov', dst=w, src=b.call('ent.Entity.getDistTo', a, ve))
    fb.op('Sub', dst=w, a=w, b=b.const('f64', BC_AT_RING))
    fb.op('JSGte', a=w, b=b.const('f64', 0), offset=u + 'c')
    fb.op('Mov', dst=w, src=b.const('f64', 0))
    fb.label(u + 'c')
    fb.op('SDiv', dst=w, a=w, b=q)


def vs_walk(fb, b, cx, fac, t, vsm, a, ve, be):
    """Strike village, inside the launch count's army loop (army `a` is one the pack counts): map `bcvsw` member = the longest walk in s of the
    counted armies to `ve` (their distance less BC_AT_RING over their own speed, clamped as the go's walk times are: `go.py` BC_KS_SPD_MIN /
    MAX x CONTEST_SPD); the stamp map `bcvswt` restarts the maximum on each new pass. The village is vanilla's walk (ArmySiege), as the
    muster's village gate prices it: the straight distance, not the base column's zone route."""
    skip = _uid('vsw')
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('JNotEq', a=ve, b=be, offset=skip)
    mw, mwt = (_global_map(fb, b, cx, n) for n in bks.VS_WALK)
    w, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _walk_s(fb, b, cx, a, ve, w)
    old = b.call('haxe.ds.ObjectMap.get', mwt, fb.dyn(fac))
    fb.op('JNull', reg=old, offset=skip + 'r')
    fb.op('SafeCast', dst=q, src=old)
    fb.op('JSGte', a=q, b=t, offset=skip + 'm')  # this pass's maximum
    fb.label(skip + 'r')
    b.call('haxe.ds.ObjectMap.set', mwt, fb.dyn(fac), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', mw, fb.dyn(fac), fb.dyn(b.const('f64', 0)))
    fb.label(skip + 'm')
    cur = _map_val(fb, b, cx, mw, fac, skip + 's')
    fb.op('JSGte', a=cur, b=w, offset=skip)
    fb.label(skip + 's')
    b.call('haxe.ds.ObjectMap.set', mw, fb.dyn(fac), fb.dyn(w))
    fb.label(skip)


def vs_shift(fb, b, cx, fac, vsm, ve, be, age, go, wait, fresh=False):
    """Arrival sync of the strike village's pack launch. `age` (f64 register) = s since the coalition's launch (`bcffgo`); this member's own launch is
    later by its wait = (the longest walk of the gathered packs, map `bcvsd`) - (its own walk, `bcvsw`): the packs land together, not in the
    order of their walks (killplan 112940: the members' gathering points lay 140-290 from the village, one launch time for all). Shifts `age`
    by it; while it is still negative the member is waiting: `go` (the launch bool) is cleared and the jump to `wait` is taken. `fresh`: the
    launch is this very pass (age 0). A member that has posted no walk (it never counted) or a village with no `bcvsd` waits no time."""
    skip = _uid('vss')
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('JNotEq', a=ve, b=be, offset=skip)
    wd, ow = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.VS_DLY), ve, skip, dst=wd)
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.VS_WALK[0]), fac, skip, dst=ow)
    fb.op('Sub', dst=wd, a=wd, b=ow)
    fb.op('JSLte', a=wd, b=b.const('f64', 0), offset=skip)
    if fresh:
        fb.op('Mov', dst=age, src=b.const('f64', 0))
    fb.op('Sub', dst=age, a=age, b=wd)
    fb.op('JSGte', a=age, b=b.const('f64', 0), offset=skip)
    fb.op('Bool', dst=go, value=False)
    fb.op('JAlways', offset=wait)
    fb.label(skip)


def vs_released(fb, b, cx, t, vo, ve, yes):
    """Raid (the `foot` hold): jump to `yes` when the strike on village `ve` of leader `vo` is not live, so the raid holds off it no longer.
    V is held against the raids (`bcffc`) for the pack that launches on it; a pack that never launched stays out of the raid's way no longer than
    one siege plus the walk: V picked, and no launch (`bcffgo`) on it, for BC_FF_GO_T + the longest gathered walk (`bcvsd`) s. 144005: the
    hold ran Fremen g6820-7240, Harkonnen g6950, Smugglers g7050-7460 (`raid skip why foot` x8 on Lardah / Mimha) with no pack on either.
    The raid on a leader's village is a Liberate, never a Pillage (raidlaunch.py: Devastated keeps the workshop passive). Falls through for any
    other village, for a village in a live strike and for a null owner."""
    skip = _uid('vsr')
    rl = fb.reg(cx.t('f64'))
    fb.op('JNull', reg=vo, offset=skip)
    vv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.VS_VIL), fb.dyn(vo))
    fb.op('JNull', reg=vv, offset=skip)
    fb.op('JNotEq', a=b.cast(vv, 'ent.Entity'), b=ve, offset=skip)
    fb.op('Mov', dst=rl, src=b.const('f64', BC_FF_GO_T))
    wd = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.VS_DLY), fb.dyn(ve))
    fb.op('JNull', reg=wd, offset=skip + 'p')
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=wd)
    fb.op('Add', dst=rl, a=rl, b=q)
    fb.label(skip + 'p')
    pa = _age(fb, b, cx, _global_map(fb, b, cx, bks.VS_VIL_T), vo, t, skip)
    fb.op('JSLt', a=pa, b=rl, offset=skip)
    ga = _age(fb, b, cx, _global_map(fb, b, cx, bks.FOOT_GO), ve, t, yes)
    fb.op('JSGte', a=ga, b=rl, offset=yes)
    fb.label(skip)


def vs_xthrottle(fb, b, cx, fac, vs2, period, skip):
    """The `footx` row's throttle: once per `period` s per faction, and its own turn (map `bcffxv`) for the second run of a level-2 pass (`vs2`): the
    first run's row of the same pass took the faction's turn, so the second run's ending (V refused on power / reach, no candidate) left no row
    (125938 Fremen / Harkonnen g6100-6700). Jumps to `skip` when throttled."""
    u = _uid('vsk')
    fb.op('JTrue', cond=vs2, offset=u + 'v')
    _throttle(fb, b, cx, 'bcffxx', fac, period, skip)
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'v')
    _throttle(fb, b, cx, 'bcffxv', fac, period, skip)
    fb.label(u + 'd')


def vs_l2(fb, b, cx, fac, t, lo, vsm, vs2, ffnk):
    """Muster, phase 0 (attrition) of a level-2 member whose foothold pick ended with no village: it takes the leader's strike village V
    rather than idle (killplan 112940: `footx` why 5 on every pass). Base outranks the village, so: no strike when the entry bar is met or
    unread (map `bcrr` fresh and under 1: the muster can start, the phase section posts it every pass), none while the chain waits on
    Authority (`ffnk` > 0: a refused candidate's Annex cost; V's Annex would spend it), none from level 1 (`lo`, its own section) or in the
    strike pass itself (`vsm`). The pass re-enters `vsx_s` -> `be_d` as a level-1 member with `be` = V: the numbers / phase / posts of this
    pass already ran (`lo` skips them), the base state is untouched, `vs2` marks the second run (its staging post and its no-village exit)."""
    skip = _uid('vsq')
    fb.op('JTrue', cond=lo, offset=skip)
    fb.op('JTrue', cond=vsm, offset=skip)
    fb.op('JSGt', a=ffnk, b=b.const('f64', 0), offset=skip)
    rq = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REACH), fac, skip)
    ra = _age(fb, b, cx, _global_map(fb, b, cx, bks.REACH_T), fac, t, skip)
    fb.op('JSGt', a=ra, b=b.const('f64', bks.REACH_FRESH), offset=skip)
    fb.op('JSGte', a=rq, b=b.const('f64', 1), offset=skip)
    fb.op('Bool', dst=vs2, value=True)
    fb.op('JAlways', offset='vsx_s')
    fb.label(skip)


def vs_yield(fb, b, cx, fac, t, vo, ve, skip, hold=None, why=None, own=None, their=None, gate=None):
    """Strat press / raid (strat.py, raidlaunch.py): jump to `skip` when faction `fac` is in the coalition village strike on leader `vo` (its
    membership stamp `bcvsm` / `bcvsmt`, posted first in every strike pass, names the leader's strike village) and the village `ve` of that
    leader is not the strike village. The press then has one leader village, V (its pick drops the others, its keep drops a walking press on
    another): the members never split their armies over two leader villages. Falls through for V itself, for every other owner and for a
    faction that is not in the strike. `hold` (a bool register): true falls through too (the keep: an occupation under way finishes);
    `own` / `their` (f64 registers; `gate` a bool register that must be true for the test to apply): the member's own spare power alone beats that
    village's side at the bar V is judged at (BK_PRESS), so it is a
    capture that needs no partner and cuts the leader's Hegemony as V would: it stands (125938 Smugglers: Tuoin, M 715k against H 322k, was
    pressed and dropped 10 s later for V = Sadram, H 627-800k, hw 0, that no partner came to); `why` (a String register) is set to 'vs' on the jump."""
    mvv, mvt = (_global_map(fb, b, cx, n) for n in bks.VS_MEM)
    ok = _uid('vsy')
    bq = fb.reg(cx.t('f64'))
    if hold is not None:
        fb.op('JTrue', cond=hold, offset=ok)
    if own is not None:
        if gate is not None:
            fb.op('JFalse', cond=gate, offset=ok + 'g')
        fb.op('Mul', dst=bq, a=their, b=_ratio(fb, b, BK_PRESS))
        fb.op('JSGte', a=own, b=bq, offset=ok)
        fb.label(ok + 'g')
    vv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.VS_VIL), fb.dyn(vo))
    fb.op('JNull', reg=vv, offset=ok)
    pv = b.call('haxe.ds.ObjectMap.get', mvv, fb.dyn(fac))
    fb.op('JNull', reg=pv, offset=ok)
    fb.op('JNotEq', a=b.cast(pv, 'ent.Entity'), b=b.cast(vv, 'ent.Entity'), offset=ok)
    age = _age(fb, b, cx, mvt, fac, t, ok)
    fb.op('JSGt', a=age, b=b.const('f64', VS_FRESH), offset=ok)
    fb.op('JEq', a=ve, b=b.cast(vv, 'ent.Entity'), offset=ok)
    if why is not None:
        fb.op('Mov', dst=why, src=fb.string('vs'))
    fb.op('JAlways', offset=skip)
    fb.label(ok)
