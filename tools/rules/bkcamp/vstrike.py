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

What: a level-1 member (kill rejected: no base strike runs, none is ever blocked; a level-2 member and level 0 never enter here) runs the
muster's attrition capture (`muster.py`: pack at the gathering point, one siege, Annex, else Liberate, else Pillage) with ONE village of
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
Not touched: the base campaign (level >= 1 plan members at level 2 run their own phases; this section ends the pass for them before it
starts), the strat press and raid (they keep the armies this section leaves unclaimed), the denial / chain / reach readings (skipped under
`cpm`, as in capture mode).

Log `bcamp` act `vstrike` (f, vd, tf, tgt V, hw its Hegemony weight), once per VS_LOG_T s per faction; the capture logs the usual `footx` /
`footcap` (with `tu` the turret cover and `jc` the partners' credit) / `footgo` / `footann` rows."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_target
from rules import bkstate as bks
from rules.bkcamp.shared import *  # noqa: F401,F403

VS_STALE_T = 600     # s the strike village holds with no pack launched on it before the next best replaces it
VS_FRESH = 4 * BC_T  # s a member's post counts (the muster posts every pass, BC_T)
VS_LOG_T = 30        # s between `vstrike` rows per faction


def vs_post(fb, b, cx, fac, ve, t, kind, val):
    """Member `fac` posts `val` (an f64 register) as its power for the strike on village `ve` (kind: bkstate.VS_FREE / VS_GATH)."""
    mv, mvv, mvt = kind
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, mv), fb.dyn(fac), fb.dyn(val))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, mvv), fb.dyn(fac), fb.dyn(ve))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, mvt), fb.dyn(fac), fb.dyn(t))


def vs_credit(fb, b, cx, st, t, fac, ve, kind, dst):
    """dst (f64 register) = the sum of the other members' fresh posts (`kind`) for village `ve`: factions at war with the leader that are
    not at war with `fac`, posted for this very village within VS_FRESH s. 0 when none."""
    u = _uid('vsc')
    mv, mvv, mvt = (_global_map(fb, b, cx, n) for n in kind)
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
    is posted, and the partners' fresh posts for the same village join ffp (ffjc = their sum)."""
    skip = _uid('vsp')
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('JNotEq', a=tgt, b=be, offset=skip)
    fb.op('Mul', dst=ffq, a=ffh, b=_ratio(fb, b, BK_PRESS))
    vs_post(fb, b, cx, fac, tgt, t, bks.VS_FREE, ffp)
    vs_credit(fb, b, cx, st, t, fac, tgt, bks.VS_FREE, ffjc)
    fb.op('Add', dst=ffp, a=ffp, b=ffjc)
    fb.label(skip)


def vs_need(fb, b, vsm, ffv, be, ffh, ffcap, ffneed):
    """The pick's send cap and launch need in a strike: no cap (the whole stack goes, user: plow through with all units), BK_PRESS x ffh for V."""
    skip = _uid('vsn')
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('Mov', dst=ffcap, src=b.const('f64', 1 << 30))
    fb.op('JNotEq', a=ffv, b=be, offset=skip)
    fb.op('Mul', dst=ffneed, a=ffh, b=_ratio(fb, b, BK_PRESS))
    fb.label(skip)


def vs_launch(fb, b, cx, st, t, fac, vsm, ffv, be, ffgk, dst):
    """dst = the power the pack's launch test reads: ours gathered, plus (strike village) the partners' fresh gathered posts; ours is posted. The
    launch (`bcffgo`, per village) is then every partner's: their packs send too, so the stacks leave together."""
    skip = _uid('vsl')
    gc = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dst, src=ffgk)
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('JNotEq', a=ffv, b=be, offset=skip)
    vs_post(fb, b, cx, fac, ffv, t, bks.VS_GATH, ffgk)
    vs_credit(fb, b, cx, st, t, fac, ffv, bks.VS_GATH, gc)
    fb.op('Add', dst=dst, a=dst, b=gc)
    fb.label(skip)
