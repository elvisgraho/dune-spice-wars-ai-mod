"""Whether contact warrants leaving the route (docs/COMBAT-PUSH.md item 2; AI-POLICY "Base-kill campaign: contact on the
march"). The one decision of every writer that can turn a marching or sieging army onto an enemy: the en-route strike
(start, join, refresh: rules/strike.py), micro's final ArmyFight target after the focus substitution and the old-target
stickiness (rules/micro.py `_resend_pre`), and the raze's return to the siege (rules/bkcamp/raze.py). The campaign sets the
destination; this only says whether a fight with `e` is worth leaving it for. WHICH enemy a group fights is another rule's
(focus selection); a dispatch stays with its owners.

aimod_leave(a, e, d) -> i32, `d` the destination (null: the campaign's base for an army the campaign owns; any other army
with no destination is no marcher and nothing is refused). A negative verdict refuses; the callers log it (`divert`).
  LV_OK     0  nothing refused: not an army target, not a campaign marcher, or an error (the vanilla behavior stands)
  LV_FIRE   1  fights from where it stands: `e` is within LV_FIRE_R of `a`, or is shooting `a` itself: no walk, no route left
  LV_BLOCK  2  `e` is no farther from the destination than `a` (it stands on the next leg) and the walk to it and back on the
               route (dist(a, e) + dist(e, d) - dist(a, d)) still reaches the go's strike window in time
  LV_ENGAGE 3  a wave member (left with this go's wave) and `e` is contesting the siege or our approach (within BK_ENGAGE_R of
               the base, blocking ahead within dist(a, be) + 25, within a.attackRange + 25, or fighting a friendly army nearby)
  LV_CHASE -1  a wave member and `e` is genuinely pulling/kiting our army AWAY from the base (farther than BK_ENGAGE_R and
               farther than dist(a, be) + 25, outside LV_FIRE_R and attackRange + 25, and not fighting our army)
  LV_BEHIND -2 `e` is farther from the destination than `a`: behind or beside the column (a scout at the tail must not pull
               the front back; a runner falling back to its base draws the stack off its target: Fremen's Annex of
               Harrekh, 12 armies died under Carthag)
  LV_LATE  -3  the detour would put `a` on the strike point after the go's window closes (go due + BC_KS_GATHER_MAX)
  LV_OFFROUTE -4 a marcher still walking to the ring (farther from the base than BC_ARR_RING + BC_KS_AT) judges `e` against the
               route it walks, the leg to the go's ring point, not the straight line to the base: `e` blocks the leg only when
               the walk there and back costs at most LV_BLOCK_X more than the leg (dist(a, e) + dist(e, ring) - dist(a, ring));
               an enemy beside the route, or at the base beyond the ring, is the ring's and the wave's fight, not a detour for
               one marcher (killplan 043714: Smugglers' 2435 and Fremen's marchers 250-290 out were sent by focus at a hero
               standing at the base, a Marauder 100 past the ring and A_Soldiers 100 west of the route: "no farther from the
               base than a" held for every defender; the stack moved 150 units in 60 g and was strung out into the fight)
A fresh `flee` or emergency Move is never judged here: the callers leave an owned army alone before they ask."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.armyclaims import _campaign_owned, _bk_target

LV_OK, LV_FIRE, LV_BLOCK, LV_ENGAGE = 0, 1, 2, 3
LV_CHASE, LV_BEHIND, LV_LATE, LV_OFFROUTE = -1, -2, -3, -4
LV_BLOCK_X = 35  # extra walk (there and back, beyond the leg) at which an enemy still stands on the marcher's route (a guess: one LV_FIRE_R)
LV_FIRE_R = 35  # an army this close to an enemy shoots it where it stands (a Hawk's range 35, the BK_ENGAGE_R note; a guess)
LV_APPROACH_PAD = 25  # enemy within dist(a, be) + this or a.attackRange + this is blocking/contesting approach, not kiting
LV_ALLY_FIGHT_R = 180  # enemy fighting a friendly army within this of `a` is contesting our battle, not kiting away
DIVERT_T = 10   # s: a refusal row per army and source at most this often


def _atk_ignore_range_ref(fb, cx):
    """Null ref<bool> for AttackComponent.hasAnyEligibleAttackCombo's optional ?ignoreRange (null -> defaults true)."""
    t = cx.code.types[cx.fn('ent.comp.AttackComponent.hasAnyEligibleAttackCombo').type.value].definition.args[2].value
    r = fb.reg(t)
    fb.op('Null', dst=r)
    return r


def can_hit_target(fb, b, cx, attacker, target, no, ref=None):
    """Fall through when `attacker` (ent.Entity / ent.Army) has an eligible attack combo for `target`, ignoring maxRange
    (exact engine idiom from ent.Army.canAutoFightWith / updateCurrentAction: plane Ground/Air/All, combo minRange, disarm;
    note AttackComponent.canAttack enforces maxRange and rejects melee/ranged units not yet in weapon range).
    Null-safe on `attacks == null` (minimal probe fixtures): falls through (allow). Jumps to `no` when ineligible."""
    ok = _uid('ahit')
    atk = b.field(attacker, 'attacks')
    fb.op('JNull', reg=atk, offset=ok)
    if ref is None:
        ref = _atk_ignore_range_ref(fb, cx)
    te = target
    if fb.regs[target] != cx.t('ent.Entity'):
        te = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=te, src=target)
    fb.op('JFalse', cond=b.call('ent.comp.AttackComponent.hasAnyEligibleAttackCombo', atk, te, ref), offset=no)
    fb.label(ok)


def wave_chase(fb, b, cx, army, fac, te, t, no, member=None):
    """Fall through ONLY when `army` is a wave member of the base-kill campaign (left with a wave of its faction's current go
    within DR_WAVE_T s, map WAVE_LEFT >= GO_TIME, still claimed) and `te` is genuinely pulling/kiting our army AWAY from the
    campaign's base: farther than BK_ENGAGE_R from `be`, farther than dist(army, be) + LV_APPROACH_PAD, farther than
    army.attackRange + LV_APPROACH_PAD from `army`, and not fighting a nearby friendly army. Jump to `no` when `army` is no
    wave member (or `te` no army), and to `member` (default `no`) when it is one and `te` is contesting the siege/approach.
    `fac` = the faction register, `t` = state time."""
    u = _uid('wch')
    b.as_a(te, 'ent.Army', no)
    wl = bks.wave_left(fb, b, cx, army, no)
    gv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_TIME), fb.dyn(fac))
    fb.op('JNull', reg=gv, offset=no)
    gt = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=gt, src=gv)
    fb.op('JSLt', a=wl, b=gt, offset=no)
    fb.op('Sub', dst=wl, a=t, b=wl)
    fb.op('JSGt', a=wl, b=b.const('f64', DR_WAVE_T), offset=no)
    _campaign_owned(fb, b, cx, army, t, u + 'co', no)
    fb.label(u + 'co')
    ld = _bk_target(fb, b, cx, fac, no)
    be = bks.camp_base(fb, b, cx, fac, ld, no)
    eng = member or no
    dte = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dte, src=b.call('ent.Entity.getDistTo', te, be))
    fb.op('JSLte', a=dte, b=b.const('f64', BK_ENGAGE_R), offset=eng)
    # Do not refuse an enemy blocking/contesting our approach to the base (dist(e, be) <= dist(a, be) + 25)
    dab = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dab, src=b.call('ent.Entity.getDistTo', army, be))
    fb.op('Add', dst=dab, a=dab, b=b.const('f64', LV_APPROACH_PAD))
    fb.op('JSLte', a=dte, b=dab, offset=eng)
    # Do not refuse an enemy within weapon engagement range + 25 of our army
    dat = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dat, src=b.call('ent.Entity.getDistTo', army, te))
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=army)
    rng = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rng, src=b.call('ent.Entity.get_attackRange', ae))
    fb.op('Add', dst=rng, a=rng, b=b.const('f64', LV_APPROACH_PAD))
    fb.op('JSLte', a=dat, b=rng, offset=eng)
    # Do not refuse an enemy actively fighting a friendly army within our local battle
    fb.op('JSGt', a=dat, b=b.const('f64', LV_ALLY_FIGHT_R), offset=u + 'nf')
    ft = b.call('ent.Entity.getFightingTarget', te)
    fb.op('JNull', reg=ft, offset=u + 'nf')
    b.as_a(ft, 'ent.Army', u + 'nf')
    fb.op('JEq', a=b.call('ent.Entity.get_owner', ft), b=fac, offset=eng)
    fb.label(u + 'nf')


def build_leave(cx):
    """aimod_leave(a, e, d) -> i32 (see the module doc). Traps its own errors: LV_OK."""
    from rules.bkcamp.go import BC_KS_GATHER_MAX  # go.py imports micro, which reads this module's helper by name only
    from rules.bkcamp.shared import BC_ARR_RING, BC_KS_AT
    ent = cx.t('ent.Entity')
    fb = FB(cx, [ent, ent, ent], cx.t('i32'))
    b = B(fb)
    res = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=res, src=b.const('i32', LV_OK))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    army = b.as_a(0, 'ent.Army', 'end')
    enemy = b.as_a(1, 'ent.Army', 'end')  # an army target only: a turret / structure target keeps its callers' rules
    # Never divert or leave siege for an enemy this army's attack combos cannot hit (e.g. ground melee/flamer vs flying A_Ship):
    # checked BEFORE LV_FIRE so standing under an untargetable ship never triggers self-defense refusal of ArmySiege.
    can_hit_target(fb, b, cx, army, 1, 'lv_cant')
    fb.op('JAlways', offset='lv_can')
    fb.label('lv_cant')
    fb.op('Mov', dst=res, src=b.const('i32', LV_CHASE))
    fb.op('JAlways', offset='end')
    fb.label('lv_can')
    fac = b.call('ent.Entity.get_owner', army)
    fb.op('JNull', reg=fac, offset='end')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    # fire from where it stands (self-defense): ALWAYS above wave_chase so kiting guard never blocks fighting back
    dae, ded, dad, dq = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=dae, src=b.call('ent.Entity.getDistTo', 0, 1))
    fb.op('JSGt', a=dae, b=b.const('f64', LV_FIRE_R), offset='lv_nf')
    fb.op('Mov', dst=res, src=b.const('i32', LV_FIRE))
    fb.op('JAlways', offset='end')
    fb.label('lv_nf')
    ft = b.call('ent.Entity.getFightingTarget', 1)
    fb.op('JNull', reg=ft, offset='lv_wc')
    fb.op('JNotEq', a=ft, b=0, offset='lv_wc')  # it is shooting this very army
    fb.op('Mov', dst=res, src=b.const('i32', LV_FIRE))
    fb.op('JAlways', offset='end')
    fb.label('lv_wc')
    # a wave member of the campaign's current go refuses only enemies genuinely kiting away from the base
    wave_chase(fb, b, cx, army, fac, enemy, t, 'lv_nw', member='lv_en')
    fb.op('Mov', dst=res, src=b.const('i32', LV_CHASE))
    fb.op('JAlways', offset='end')
    fb.label('lv_en')
    fb.op('Mov', dst=res, src=b.const('i32', LV_ENGAGE))
    fb.op('JAlways', offset='end')
    fb.label('lv_nw')
    dest = fb.reg(ent)
    ringm = fb.reg(cx.t('bool'))  # the verdict reads the leg to the ring point (set below)
    fb.op('Bool', dst=ringm, value=False)
    fb.op('Mov', dst=dest, src=2)
    fb.op('JNotNull', reg=dest, offset='lv_hd')
    # no destination: the campaign's own marchers walk to its base; any other army is no marcher (nothing refused)
    _campaign_owned(fb, b, cx, army, t, 'lv_co', 'end')
    fb.label('lv_co')
    ld = _bk_target(fb, b, cx, fac, 'end')
    be = bks.camp_base(fb, b, cx, fac, ld, 'end')
    fb.op('Mov', dst=dest, src=be)
    fb.label('lv_hd')
    fb.op('Mov', dst=ded, src=b.call('ent.Entity.getDistTo', 1, dest))
    fb.op('Mov', dst=dad, src=b.call('ent.Entity.getDistTo', 0, dest))
    # a marcher still walking to the ring (farther from the base than the ring and its on-point tolerance) is judged on its
    # route, the leg to the go's ring point: ded / dad become the distances to that point (the window below reads only
    # their difference); anything else (a wave or ring army, another destination, no ring point of this go) keeps the base.
    # Pre-commit (no active bks.STRIKE on dest for this go), an enemy inside BC_ARR_RING of the campaign base is off-route
    # (never walk pre-commit marchers into the base's guns; LV_FIRE above still permits self-defense).
    ld2 = _bk_target(fb, b, cx, fac, 'lv_rn')
    be2 = bks.camp_base(fb, b, cx, fac, ld2, 'lv_rn')
    fb.op('JNotEq', a=be2, b=dest, offset='lv_rn')
    lsv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(dest))
    fb.op('JNull', reg=lsv, offset='lv_pc')
    lgb = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO), fb.dyn(dest))
    fb.op('JNull', reg=lgb, offset='lv_pc')
    lsq, lgq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=lsq, src=lsv)
    fb.op('SafeCast', dst=lgq, src=lgb)
    fb.op('JSGte', a=lsq, b=lgq, offset='lv_cs')
    fb.label('lv_pc')
    fb.op('JSGte', a=ded, b=b.const('f64', BC_ARR_RING), offset='lv_cs')
    fb.op('Mov', dst=res, src=b.const('i32', LV_OFFROUTE))
    fb.op('JAlways', offset='end')
    fb.label('lv_cs')
    fb.op('JSLte', a=dad, b=b.const('f64', BC_ARR_RING + BC_KS_AT), offset='lv_rn')
    rtv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KS_RING_T), fb.dyn(dest))
    fb.op('JNull', reg=rtv, offset='lv_rn')
    rxv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KS_RING_X), fb.dyn(dest))
    fb.op('JNull', reg=rxv, offset='lv_rn')
    ryv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KS_RING_Y), fb.dyn(dest))
    fb.op('JNull', reg=ryv, offset='lv_rn')
    gv2 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_TIME), fb.dyn(fac))
    fb.op('JNull', reg=gv2, offset='lv_rn')
    rq, rg, rx, ry, rtmp = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('SafeCast', dst=rq, src=rtv)
    fb.op('SafeCast', dst=rg, src=gv2)
    fb.op('JSLt', a=rq, b=rg, offset='lv_rn')  # a ring point of an earlier go
    fb.op('SafeCast', dst=rx, src=rxv)
    fb.op('SafeCast', dst=ry, src=ryv)
    _dist2(fb, b, 1, rx, ry, ded, rtmp)
    fb.op('Mov', dst=ded, src=b.call('hxd.$Math.sqrt', ded))
    _dist2(fb, b, 0, rx, ry, dad, rtmp)
    fb.op('Mov', dst=dad, src=b.call('hxd.$Math.sqrt', dad))
    fb.op('Bool', dst=ringm, value=True)
    fb.label('lv_rn')
    fb.op('JSLte', a=ded, b=dad, offset='lv_ah')
    fb.op('Mov', dst=res, src=b.const('i32', LV_BEHIND))
    fb.op('JAlways', offset='end')
    fb.label('lv_ah')
    # on the ring route: an enemy beside it is no blocker (the walk there and back beyond the leg is more than LV_BLOCK_X)
    fb.op('JFalse', cond=ringm, offset='lv_nx')
    fb.op('Add', dst=dq, a=ded, b=dae)
    fb.op('Sub', dst=dq, a=dq, b=dad)
    fb.op('JSLte', a=dq, b=b.const('f64', LV_BLOCK_X), offset='lv_nx')
    fb.op('Mov', dst=res, src=b.const('i32', LV_OFFROUTE))
    fb.op('JAlways', offset='end')
    fb.label('lv_nx')
    # the go's strike window: the walk to it and back on the route must still reach the strike point before the strike is
    # decided whatever the ring holds (go due + BC_KS_GATHER_MAX); outside a go (no due of this go) the window is open
    fb.op('Mov', dst=res, src=b.const('i32', LV_BLOCK))
    dv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_DUE), fb.dyn(dest))
    fb.op('JNull', reg=dv, offset='end')
    gv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_TIME), fb.dyn(fac))
    fb.op('JNull', reg=gv, offset='end')
    gt = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=gt, src=gv)
    fb.op('SafeCast', dst=dq, src=dv)
    fb.op('JSLt', a=dq, b=gt, offset='end')  # a due of an earlier go
    fb.op('Add', dst=dq, a=dq, b=b.const('f64', BC_KS_GATHER_MAX))
    fb.op('Add', dst=ded, a=ded, b=dae)
    fb.op('Sub', dst=ded, a=ded, b=dad)  # the detour: there and back on the route
    fb.op('Mul', dst=ded, a=ded, b=b.const('f64', 1.0 / CONTEST_SPD))
    fb.op('Add', dst=ded, a=ded, b=t)
    fb.op('JSLte', a=ded, b=dq, offset='end')
    fb.op('Mov', dst=res, src=b.const('i32', LV_LATE))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def divert_log(fb, b, cx, helpers, fac, army, act, src, tgt, *, code=None, why=None, throttle=False, skip=None):
    """One `divert` row (the march / fight decision, per go and army): f, a, act (`refuse`: a fight not worth the route;
    `start`: a strike took the army off it; `end`: the strike ended and the army is released toward its objective; `back`: the
    raze sent the siege again), src (strike / micro / focus / stick / raze), go (the faction's go time, 0 outside one), tgt
    (the enemy), k (the aimod_leave verdict, 0 when none) and why. `army` / `tgt` entity registers, `fac` the faction
    register, `why` a String register or text. `throttle`: at most one row per army and source per DIVERT_T s (jump to `skip`)."""
    if throttle:
        _throttle(fb, b, cx, 'dvrt_' + src, army, DIVERT_T, skip)
    gq = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=gq, src=b.const('f64', 0))
    nogo = _uid('dvg')
    gv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_TIME), fb.dyn(fac))
    fb.op('JNull', reg=gv, offset=nogo)
    fb.op('SafeCast', dst=gq, src=gv)
    fb.label(nogo)
    kq = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=kq, src=code if code is not None else b.const('i32', 0))
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=army)
    te = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=te, src=tgt)
    _log_ev(fb, b, cx, helpers, 'divert', [('f', fb.get(fac, 'kind')), ('a', ae), ('act', act), ('src', src), ('go', gq),
                                           ('tgt', te), ('k', fb.dyn(kq)), ('why', why if why is not None else '-')])
