"""Fight-retreat eligibility and terrain, supply and mission balance adjustments."""
from types import SimpleNamespace

from rules.common import *  # noqa: F401,F403
from rules.armyclaims import _bk_partner, _bk_target, _campaign_owned
from rules.vgate import gate_site
from rules import bkstate as bks
from rules.bkcamp.shared import BC_DR_AT, BC_FF_GO_T, _take, _give
from rules.rotate import rotate_block
from rules.heal.homehold import _rt_mbd, _rt_homehold
from rules.heal.vlatch import vanilla_latch



def _wave_near(fb, b, cx, wx, wy, wave, dist):
    """The fight at centroid (wx, wy) as the base campaign sees it. wave (f64 register) = 1 when one of our armies within
    FLEE_R of it left with a wave of our faction's current go (map WAVE_LEFT >= GO_TIME, within DR_WAVE_T s: the
    resupply hold's test, heal/picks.py), else 0; dist (f64) = the nearest such army's distance to the campaign base B
    (the campaign's bound base, bkstate.camp_base), -1 when there is none or no go / base."""
    zero = b.const('f64', 0)
    fb.op('Mov', dst=wave, src=zero)
    fb.op('Mov', dst=dist, src=b.const('f64', -1))
    done, head, upd = _uid('wnd'), _uid('wnl'), _uid('wnu')
    ld = _bk_target(fb, b, cx, 1, done)
    gv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_TIME), fb.dyn(1))
    fb.op('JNull', reg=gv, offset=done)
    gt = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=gt, src=gv)
    be = bks.camp_base(fb, b, cx, 1, ld, done)  # the campaign base this faction is bound to
    now = b.field(_state(fb, b, cx), 'time')
    arr, alen = _my_armies(fb, b, 1, done)
    i = fb.reg(cx.t('i32'))
    a = _army_loop(fb, b, arr, alen, i, head, done)
    dx, dy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _dist2(fb, b, a, wx, wy, dx, dy)
    fb.op('JSGt', a=dx, b=b.const('f64', FLEE_R * FLEE_R), offset=head)
    wl = bks.wave_left(fb, b, cx, a, head)
    fb.op('JSLt', a=wl, b=gt, offset=head)
    fb.op('Sub', dst=wl, a=now, b=wl)
    fb.op('JSGt', a=wl, b=b.const('f64', DR_WAVE_T), offset=head)
    fb.op('Mov', dst=wave, src=b.const('f64', 1))
    d = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', a, be))
    fb.op('JSLt', a=dist, b=zero, offset=upd)
    fb.op('JSGte', a=d, b=dist, offset=head)
    fb.label(upd)
    fb.op('Mov', dst=dist, src=d)
    fb.op('JAlways', offset=head)
    fb.label(done)


def _wave_hold(fb, b, cx, helpers, bal, zforce):
    """Wave hold, after the balance is final (terrain, supply, bkbal, bkdr): a fight with a wave army of
    the current go within BC_DR_AT of B (`_wave_near`), while our direct raze runs (RAZE_ACT within BK_DR_LIVE s), whose
    balance is at or under RETREAT is held: balance RETREAT + 0.01, so neither vanilla nor our latch retreats it. While
    the go runs the campaign owns the wave: it ends on the trade (`kitend`, phase.py) or its time caps, one army leaves
    on its life bar (rotate.py), a starving or dying one goes through the Resupply rules; the balance is no judge of
    the go (the M / D keep bar was deleted for the same reason). Not over a deliberate 0 (`zforce`). Logs `stay`
    (f, why wraze, adj%, dB) once per warzone per 5 s."""
    g = fb.try_()
    end = _uid('whe')
    fb.op('JTrue', cond=zforce, offset=end)
    fb.op('JSGt', a=bal, b=_ratio(fb, b, RETREAT), offset=end)
    fb.op('JNull', reg=0, offset=end)
    t = fb.reg(cx.t('f64'))
    _age(fb, b, cx, _global_map(fb, b, cx, bks.RAZE_ACT), 1, b.field(_state(fb, b, cx), 'time'), end, dst=t)
    fb.op('JSGt', a=t, b=b.const('f64', BK_DR_LIVE), offset=end)
    c = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=c, offset=end)
    wv, wd = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _wave_near(fb, b, cx, b.field(c, 'x'), b.field(c, 'y'), wv, wd)
    fb.op('JSLte', a=wv, b=b.const('f64', 0), offset=end)
    fb.op('JSGt', a=wd, b=b.const('f64', BC_DR_AT), offset=end)
    adj = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=adj, src=bal)
    fb.op('Add', dst=bal, a=_ratio(fb, b, RETREAT), b=_ratio(fb, b, 0.01))
    _throttle(fb, b, cx, 'wraze', 0, 5, end)
    _log_ev(fb, b, cx, helpers, 'stay', [('f', fb.get(1, 'kind')), ('why', 'wraze'), ('adj%', adj), ('dB', wd)])
    fb.label(end)
    fb.end_try(g)


def build_mission(cx):
    """aimod_mission(fac, a) -> a is a unit of one of fac's Military orders (siege, hunt, raid: AIOrderType Military only, a Defense is no
    mission here), or an army
    the base-kill campaign owns (armyclaims._campaign_owned, CLAIM_TTL: marching to the strike point has no
    order; the low-supply recall pulled such armies home, `recall` x 11 next to Arrakeen) while its supply share is
    at least DR_HOLD_SUP (the short loop's floor): a starving owned army is judged by its orders like any other, so it no longer
    blocks the "all short and none on a mission" recall. Army.aiOrder is unreliable
    (null on many AI besiegers and on our hunts), so the order list is scanned."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    bks.march_member(fb, b, cx, 1, 'bcown', 'mnm')  # a protected marcher is on a mission, claim stamp or not
    fb.label('mnm')
    _campaign_owned(fb, b, cx, 1, b.field(_state(fb, b, cx), 'time'), 'bcown', 'nobc')
    fb.label('bcown')
    sq = _supply_share(fb, b, cx, 1, 'bcyes')  # no supply tracked: owned counts
    fb.op('JSLt', a=sq, b=_ratio(fb, b, DR_HOLD_SUP), offset='nobc')  # starving (the short loop's floor): judged by its orders
    fb.label('bcyes')
    fb.op('Bool', dst=res, value=True)
    fb.op('JAlways', offset='end')
    fb.label('nobc')
    ctrl = b.field(0, 'aiController')
    fb.op('JNull', reg=ctrl, offset='end')
    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='end')
    on = b.field(orders, 'length')
    k, idx = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Int', dst=k, ptr=cx.code.add_i32(0).value)
    b.loop_head('o')
    fb.op('JSGte', a=k, b=on, offset='end')
    o = b.cast(b.call('hl.types.ArrayObj.getDyn', orders, k), 'logic.ai.AIOrder')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=o, offset='o')
    fb.op('EnumIndex', dst=idx, value=b.field(o, 'type'))
    fb.op('JNotEq', a=idx, b=b.const('i32', MILITARY), offset='o')
    units = b.field(o, 'units')
    fb.op('JNull', reg=units, offset='o')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', units, fb.dyn(1)), offset='o')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()



def fix_retreat_all(cx):
    """Vanilla fight retreat (unitMicroManagement) runs only when every unit of every order related to the fight
    stands in that warzone: `for (order in cf.relatedOrders) for (u in order.units) if (!units.contains(u))
    checkPower = false`. One straggler, a worm-held army on rock or an order army elsewhere switched the retreat off
    for the whole fight: Harkonnen's 14-army Annex of Yawan lost 13 armies under Mar-iel / Qartnin's batteries (no
    balance read 29:33-30:57), Smugglers' 5-army harvester hunt (-100%) and Harkonnen's 2-army rebel hunt (-100% at
    12.9:1) all died with no `wzb` sample. In place, same size: that `Mov checkPower <- false` becomes `Mov x <- x`,
    so checkPower is vanilla's fight-age test alone (AI_Fight time >= AI_UnitMicroManagement_PowerBalanceCheck_Delay, 5 s). A lost fight then
    retreats and cancels its related orders, stragglers included (policy: no trickling in)."""
    f = cx.fn('logic.ai.AIUnits.unitMicroManagement')
    cont = cx.fn('hl.types.ArrayObj.contains').findex.value
    ops = f.ops
    hits = []
    for i in range(3, len(ops)):
        m, bo, jt, ca = ops[i], ops[i - 1], ops[i - 2], ops[i - 3]
        if (m.op == 'Mov' and bo.op == 'Bool' and bo.df['value'].value is False
                and bo.df['dst'].value == m.df['src'].value and jt.op == 'JTrue'
                and ca.op == 'Call2' and ca.df['fun'].value == cont):
            hits.append(i)
    if len(hits) != 1:
        raise ValueError(f'retreat-all: expected 1 contains / Bool false / Mov in unitMicroManagement, found {len(hits)}')
    i = hits[0]
    r = ops[i].df['dst'].value
    # the flag must be the one tested right before the warzone balance read (JFalse r; Bool; Ref; Call3)
    if not any(ops[k].op == 'JFalse' and ops[k].df['cond'].value == r and ops[k + 3].op == 'Call3'
               for k in range(i, min(i + 120, len(ops) - 3))):
        raise ValueError('retreat-all: the cleared flag is not the balance check guard')
    ops[i].df['dst'].value = ops[i].df['src'].value
    return {'retreat-all': f'op{i} Mov r{r} <- false -> no-op'}


def _rt_life(rc):
    """Gather: the life ratio of each of our armies in this fight (map `alr`, read by `odead`)."""
    (fb, b, cx,) = _take(rc, 'fb b cx')
    # life sample: the last life ratio of each of our armies in this fight (map `alr`: army -> ratio), read by `odead`
    # (rules/orders.py `lr`): a dead army reads 0, so its health before the death is only known from here
    fb.op('JNull', reg=0, offset='lr_d')
    fb.op('JNull', reg=1, offset='lr_d')
    lc =b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=lc, offset='lr_d')
    lcx, lcy = b.field(lc, 'x'), b.field(lc, 'y')
    lx, ly = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    lar, lal = _my_armies(fb, b, 1, 'lr_d')
    li = fb.reg(cx.t('i32'))
    la = _army_loop(fb, b, lar, lal, li, 'lrl', 'lr_d')
    _dist2(fb, b, la, lcx, lcy, lx, ly)
    fb.op('JSGt', a=lx, b=b.const('f64', FLEE_R * FLEE_R), offset='lrl')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'alr'), fb.dyn(la), fb.dyn(b.call('ent.Entity.get_lifeRatio', la)))
    fb.op('JAlways', offset='lrl')
    fb.label('lr_d')

def _rt_latch(rc):
    """Judge: the forced-retreat latch holds this fight at 0 for RETREAT_LATCH_T s; raw 1.0 (no enemy power) goes to `nopow`."""
    (fb, b, cx, bal, zforce,) = _take(rc, 'fb b cx bal zforce')
    # latch: a forced retreat of ours (disengage / trespass: balance 0) holds this fight at 0
    # for RETREAT_LATCH_T s for this faction (map `rlatch` per faction: warzone -> time), not flipping back to 1.0 while
    # its armies walk out (the Flee / Attack alternation in two fights followed trespass rows)
    fb.op('JNull', reg=0, offset='lt_d')
    fb.op('JNull', reg=1, offset='lt_d')
    ltv = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, 'rlatch', 1), fb.dyn(0))
    fb.op('JNull', reg=ltv, offset='lt_d')
    ltq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=ltq, src=ltv)
    fb.op('Sub', dst=ltq, a=b.field(_state(fb, b, cx), 'time'), b=ltq)
    fb.op('JSGte', a=ltq, b=b.const('f64', RETREAT_LATCH_T), offset='lt_d')
    fb.op('Mov', dst=bal, src=b.const('f64', 0))
    fb.op('Bool', dst=zforce, value=True)
    fb.op('JAlways', offset='end')
    fb.label('lt_d')

def _rt_zone(rc):
    """Gather: the warzone centroid and zone, terrain x balance, the `wzbv` / `wzbt` samples, the bold-op hold."""
    (fb, raw, b, cx, terrain, bal,) = _take(rc, 'fb raw b cx terrain bal')
    fb.op('JEq', a=raw, b=b.const('f64', 1), offset='nopow')  # no enemy power in the warzone
    fb.op('JNull', reg=0, offset='end')
    c = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=c, offset='end')
    gs = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gs, **{'global': cx.global_of('$Game')})
    world = b.field(b.field(gs, 'inst'), 'world')
    fb.op('JNull', reg=world, offset='end')
    cxp, cyp = b.field(c, 'x'), b.field(c, 'y')
    z = b.call('world.World.getZoneAt', world, cxp, cyp)
    t = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=t, fun=terrain, arg0=1, arg1=z)
    fb.op('Mul', dst=bal, a=bal, b=t)
    # bold ops of ours running in this zone (Sleeper Agent / Combat Drugs, rules/opsbrain.py map `opbold`): their
    # dead spawn our sleepers, drugs add 30% damage: hold the fight (user: Harkonnen retreated from Atreides with both on)
    # the balance here (terrain-adjusted, before bold) for the fight ops (rules/opsbrain.py): maps `wzbv` / `wzbt`
    # per faction, warzone -> value / time; an op on a fight this check is leaving anyway is wasted
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, 'wzbv', 1), fb.dyn(0), fb.dyn(bal))
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, 'wzbt', 1), fb.dyn(0),
           fb.dyn(b.field(_state(fb, b, cx), 'time')))
    bz = _uid('bold')
    fb.op('JNull', reg=z, offset=bz)
    bv = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, 'opbold', 1), fb.dyn(z))
    fb.op('JNull', reg=bv, offset=bz)
    bq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=bq, src=bv)
    fb.op('JSLt', a=bq, b=b.field(_state(fb, b, cx), 'time'), offset=bz)
    fb.op('Mul', dst=bal, a=bal, b=_ratio(fb, b, OPS_BOLD_K))
    fb.label(bz)
    _give(rc, cxp=cxp, cyp=cyp, t=t)

def _rt_supply(rc):
    """Judge: supply factor over our armies there (short / stranded / doomed power), the recall, the doomed hold."""
    (fb, cx, b, cxp, cyp, pw, short, land, mission, sf, bal, tot,) = _take(rc, 'fb cx b cxp cyp pw short land mission sf bal tot')
    # supply factor over our armies in the warzone (same radius as vanilla's balance)
    st, p, dx, dy = (fb.reg(cx.t('f64')) for _ in range(4))
    zero = b.const('f64', 0)
    fb.op('Mov', dst=tot, src=zero)
    fb.op('Mov', dst=st, src=zero)
    dm, dd, dry, dlim = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=dm, src=zero)
    fb.op('Mov', dst=dd, src=zero)
    doom = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=doom, value=False)
    ent_r, need = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('f64'))
    walk = _ratio(fb, b, SUP_WALK)
    r2 = b.const('f64', FLEE_R * FLEE_R)
    i, ok = fb.reg(cx.t('i32')), fb.reg(cx.t('bool'))
    arr, alen = _my_armies(fb, b, 1, 'sfdone')
    a = _army_loop(fb, b, arr, alen, i, 'sfl', 'sfdone')
    fb.op('Sub', dst=dx, a=b.field(a, 'posx'), b=cxp)
    fb.op('Sub', dst=dy, a=b.field(a, 'posy'), b=cyp)
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=dx, a=dx, b=dy)
    fb.op('JSGt', a=dx, b=r2, offset='sfl')
    fb.op('Call1', dst=p, fun=pw, arg0=a)
    fb.op('Add', dst=tot, a=tot, b=p)
    # a base-campaign army is the campaign's until its go ends (armyclaims._campaign_owned): not short here, so neither the
    # supply penalty nor the recall pulls it off the ring at full supply (Harkonnen 22908, match 152618). Dying (< LIFE_CRIT)
    # or starving (supply share < DR_HOLD_SUP, raze.py's BC_DR_SUP floor) it is judged like any other army
    _campaign_owned(fb, b, cx, a, b.field(_state(fb, b, cx), 'time'), 'sfown', 'sfco')
    fb.label('sfown')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=_ratio(fb, b, LIFE_CRIT), offset='sfco')
    bks.march_member(fb, b, cx, a, 'sfl', 'sfms')  # a protected marcher is not short: the sweep's life projection releases it when it starves
    fb.label('sfms')
    sfq = _supply_share(fb, b, cx, a, 'sfl')
    fb.op('JSLt', a=sfq, b=_ratio(fb, b, DR_HOLD_SUP), offset='sfco')
    fb.op('JAlways', offset='sfl')
    fb.label('sfco')
    fb.op('Call2', dst=ok, fun=short, arg0=1, arg1=a)
    fb.op('JFalse', cond=ok, offset='sfl')
    # stranded: can't pay the walk home anyway -> not counted as short
    fb.op('Mov', dst=ent_r, src=a)
    fb.op('Call2', dst=need, fun=land, arg0=1, arg1=ent_r)
    fb.op('Mul', dst=need, a=need, b=walk)
    fb.op('Mov', dst=dry, src=b.call('ent.Army.get_supply', a))
    fb.op('JSGte', a=dry, b=need, offset='notstr')
    fb.op('Add', dst=dm, a=dm, b=p)
    # doomed: the stretch it would walk at 0 supply kills it (DRY_DEATH_D x its health ratio)
    fb.op('Sub', dst=dry, a=need, b=dry)
    fb.op('SDiv', dst=dry, a=dry, b=walk)
    fb.op('Mul', dst=dlim, a=b.call('ent.Entity.get_lifeRatio', a), b=b.const('f64', DRY_DEATH_D))
    fb.op('JSLt', a=dry, b=dlim, offset='sfl')
    fb.op('Add', dst=dd, a=dd, b=p)
    fb.op('JAlways', offset='sfl')
    fb.label('notstr')
    fb.op('Add', dst=st, a=st, b=p)
    fb.op('JAlways', offset='sfl')
    fb.label('sfdone')
    fb.op('JSLte', a=tot, b=zero, offset='sfend')
    # recall: all short and none on a mission
    fb.op('JSLt', a=st, b=tot, offset='share')
    arr2, alen2 = _my_armies(fb, b, 1, 'share')
    i2 = fb.reg(cx.t('i32'))
    a2 = _army_loop(fb, b, arr2, alen2, i2, 'rcl', 'recall')
    fb.op('Sub', dst=dx, a=b.field(a2, 'posx'), b=cxp)
    fb.op('Sub', dst=dy, a=b.field(a2, 'posy'), b=cyp)
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=dx, a=dx, b=dy)
    fb.op('JSGt', a=dx, b=r2, offset='rcl')
    fb.op('Call2', dst=ok, fun=mission, arg0=1, arg1=a2)
    fb.op('JTrue', cond=ok, offset='share')
    fb.op('JAlways', offset='rcl')
    fb.label('recall')
    fb.op('Mov', dst=sf, src=zero)
    fb.op('Mov', dst=bal, src=zero)
    fb.op('JAlways', offset='sfend')
    fb.label('share')
    fb.op('SDiv', dst=p, a=st, b=tot)
    fb.op('Mul', dst=p, a=p, b=_ratio(fb, b, SUP_PEN))
    fb.op('Sub', dst=sf, a=sf, b=p)
    fb.op('Mul', dst=bal, a=bal, b=sf)
    fb.label('sfend')
    # doomed armies hold DOOM_SHARE of our power here: no retreat (fleeing starves them on the way); trivial / pursuit
    # below still end a fight with nothing left to win
    fb.op('JSLte', a=dd, b=zero, offset='ndoom')
    fb.op('Mul', dst=p, a=tot, b=_ratio(fb, b, DOOM_SHARE))
    fb.op('JSLt', a=dd, b=p, offset='ndoom')
    fb.op('Bool', dst=doom, value=True)
    hold = _ratio(fb, b, DOOM_HOLD)
    fb.op('JSGte', a=bal, b=hold, offset='ndoom')
    fb.op('Mov', dst=bal, src=hold)
    fb.label('ndoom')
    _give(rc, dm=dm, doom=doom, dx=dx, dy=dy, ok=ok, p=p, r2=r2, zero=zero)

def _rt_pursuit(rc):
    """Judge: the enemy power within CONTACT and the pursuit clock (map `pst` / `psp` / `psl`): balance 0 when we only chase."""
    (fb, cx, zero, b, dx, cxp, dy, cyp, p, pw, bal, r, t, r2, ok, mission,) = _take(rc, 'fb cx zero b dx cxp dy cyp p pw bal r t r2 ok mission')
    # pursuit: the enemy within CONTACT of the fight loses less than PROGRESS of its power in PURSUIT_T s = we chase an
    # army as fast as we are. Measured per warzone all the time (so the clock keeps running when a hunt ends); acted
    # on only when none of our armies there is on a mission (Military order: its own aborts decide) and the fight is
    # off our land (at home a fleeing intruder costs nothing to follow): balance 0, vanilla's retreat pulls them out
    # (a Resupply order can't). Smugglers followed an unhurt F_Trooper ~100 south from Larram under Grimpo's turret
    # for 14 s after their hunt ended
    purs = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=purs, value=False)
    q2 = fb.reg(cx.t('f64'))
    en = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=en, src=zero)
    state = _state(fb, b, cx)
    now = b.field(state, 'time')
    all_a = b.field(state, 'armies')
    alen4 = b.field(all_a, 'length')
    i4 = fb.reg(cx.t('i32'))
    c2 = b.const('f64', CONTACT * CONTACT)
    x4 = _army_loop(fb, b, all_a, alen4, i4, 'pen', 'pendone')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', x4, 1), offset='pen')  # fog: seen enemies only
    xo = b.call('ent.Entity.get_owner', x4)
    fb.op('JNotNull', reg=xo, offset='powned')
    rd = b.field(x4, 'raid')  # a neutral raider counts only when it raids us
    fb.op('JNull', reg=rd, offset='pen')
    fb.op('JNotEq', a=b.field(rd, 'targetFaction'), b=1, offset='pen')
    fb.op('JAlways', offset='phost')
    fb.label('powned')
    fb.op('JEq', a=xo, b=1, offset='pen')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, 1, xo), offset='pen')
    fb.label('phost')
    fb.op('Sub', dst=dx, a=b.field(x4, 'posx'), b=cxp)
    fb.op('Sub', dst=dy, a=b.field(x4, 'posy'), b=cyp)
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=dx, a=dx, b=dy)
    fb.op('JSGt', a=dx, b=c2, offset='pen')
    fb.op('Call1', dst=p, fun=pw, arg0=x4)
    fb.op('Add', dst=en, a=en, b=p)
    fb.op('JAlways', offset='pen')
    fb.label('pendone')
    fb.op('JSLte', a=en, b=zero, offset='pdone')
    pt_map, pp_map, ps_map = (_global_map(fb, b, cx, n) for n in ('pst', 'psp', 'psl'))
    lt, lp, q, ls = (fb.reg(cx.t('f64')) for _ in range(4))
    # stale: this warzone wasn't evaluated for a while (an earlier fight with the same object)
    seen = b.call('haxe.ds.ObjectMap.get', ps_map, fb.dyn(0))
    b.call('haxe.ds.ObjectMap.set', ps_map, fb.dyn(0), fb.dyn(now))
    fb.op('JNull', reg=seen, offset='prec')
    fb.op('SafeCast', dst=ls, src=seen)
    fb.op('Sub', dst=ls, a=now, b=ls)
    fb.op('JSGt', a=ls, b=b.const('f64', PURSUIT_STALE), offset='prec')
    last = b.call('haxe.ds.ObjectMap.get', pt_map, fb.dyn(0))
    fb.op('JNull', reg=last, offset='prec')
    fb.op('SafeCast', dst=lt, src=last)
    fb.op('SafeCast', dst=lp, src=b.call('haxe.ds.ObjectMap.get', pp_map, fb.dyn(0)))
    fb.op('Sub', dst=lt, a=now, b=lt)
    fb.op('Mul', dst=q, a=lp, b=_ratio(fb, b, 1 - PROGRESS))
    fb.op('JSLte', a=en, b=q, offset='prec')  # they lost power: a fight
    fb.op('Mul', dst=q, a=lp, b=_ratio(fb, b, 1 + PROGRESS))
    fb.op('JSGte', a=en, b=q, offset='prec')  # more of them came: a new fight
    fb.op('JSLte', a=lt, b=b.const('f64', PURSUIT_T), offset='pdone')
    fb.op('JSLte', a=bal, b=r, offset='pdone')  # leaving anyway
    fb.op('JSGt', a=t, b=b.const('f64', 1), offset='pdone')  # our own zone: vanilla keeps defending it
    arr3, alen3 = _my_armies(fb, b, 1, 'pdone')
    i3 = fb.reg(cx.t('i32'))
    a3 = _army_loop(fb, b, arr3, alen3, i3, 'pms', 'pmsdone')
    fb.op('Sub', dst=dx, a=b.field(a3, 'posx'), b=cxp)
    fb.op('Sub', dst=dy, a=b.field(a3, 'posy'), b=cyp)
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=dx, a=dx, b=dy)
    fb.op('JSGt', a=dx, b=r2, offset='pms')
    fb.op('Call2', dst=ok, fun=mission, arg0=1, arg1=a3)
    fb.op('JTrue', cond=ok, offset='pdone')
    fb.op('JAlways', offset='pms')
    fb.label('pmsdone')
    fb.op('Mov', dst=bal, src=zero)
    fb.op('Bool', dst=purs, value=True)
    fb.op('JAlways', offset='pdone')
    fb.label('prec')
    b.call('haxe.ds.ObjectMap.set', pt_map, fb.dyn(0), fb.dyn(now))
    b.call('haxe.ds.ObjectMap.set', pp_map, fb.dyn(0), fb.dyn(en))
    fb.label('pdone')
    _give(rc, en=en, purs=purs, q2=q2)

def _rt_trivial(rc):
    """Judge: off our zone, the enemy worth < TRIVIAL of our power and none of ours on a mission: balance 0."""
    (fb, cx, en, zero, bal, r, t, b, q2, tot, dx, cxp, dy, cyp, r2, ok, mission,) = _take(rc, 'fb cx en zero bal r t b q2 tot dx cxp dy cyp r2 ok mission')
    # trivial: off our zone, the enemy within CONTACT is worth < TRIVIAL of our power here and none of ours is on a
    # mission: nothing to win, balance 0 (stranded included). Atreides' 8 stranded armies (296k) followed a dying
    # F_Demo (en 2.6-4.5k: its power bounced, the pursuit clock kept resetting) into Fremen turret cover after the
    # hunt ended and were wiped out in 60 s
    triv = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=triv, value=False)
    fb.op('JSLte', a=en, b=zero, offset='tdone')
    fb.op('JSLte', a=bal, b=r, offset='tdone')  # leaving anyway
    fb.op('JSGt', a=t, b=b.const('f64', 1), offset='tdone')  # our own zone
    fb.op('Mul', dst=q2, a=tot, b=_ratio(fb, b, TRIVIAL))
    fb.op('JSGte', a=en, b=q2, offset='tdone')
    arr5, alen5 = _my_armies(fb, b, 1, 'tdone')
    i5 = fb.reg(cx.t('i32'))
    a5 = _army_loop(fb, b, arr5, alen5, i5, 'tms', 'tmsdone')
    fb.op('Sub', dst=dx, a=b.field(a5, 'posx'), b=cxp)
    fb.op('Sub', dst=dy, a=b.field(a5, 'posy'), b=cyp)
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=dx, a=dx, b=dy)
    fb.op('JSGt', a=dx, b=r2, offset='tms')
    fb.op('Call2', dst=ok, fun=mission, arg0=1, arg1=a5)
    fb.op('JTrue', cond=ok, offset='tdone')
    fb.op('JAlways', offset='tms')
    fb.label('tmsdone')
    fb.op('Mov', dst=bal, src=zero)
    fb.op('Bool', dst=triv, value=True)
    fb.label('tdone')
    _give(rc, triv=triv)

def _rt_capside(rc):
    """Pick a refuge: a skirmish beside one of our captures is no retreat (balance RETREAT + 0.01)."""
    (fb, cx, bal, r, b, cxp, cyp, zero, p, pw, tot, en,) = _take(rc, 'fb cx bal r b cxp cyp zero p pw tot en')
    # capture side fight: a fight CAPS_MIN..LOCAL from the target of one of our Military orders in Action whose
    # armies at the target (within CAPL_R) outweigh ours in this fight is a skirmish beside the capture: no retreat
    # (vanilla's retreat cancels every related order: Fremen's 11-army Annex of Had-fir, winning 12:1, was cancelled
    # by a 0.34 fight 134 out where its chasers had been, after the capture leash pulled them back in)
    csd = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=csd, value=False)
    fb.op('JSGt', a=bal, b=r, offset='csdone')
    cctl = b.field(1, 'aiController')
    fb.op('JNull', reg=cctl, offset='csdone')
    cords = b.field(b.field(cctl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=cords, offset='csdone')
    ck, cix, cj = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    cdx, cdy, occ = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    cte = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ck, src=b.field(cords, 'length'))
    b.loop_head('csl')
    fb.op('JSLte', a=ck, b=b.const('i32', 0), offset='csdone')
    fb.op('Sub', dst=ck, a=ck, b=b.const('i32', 1))
    co = b.as_a(b.call('hl.types.ArrayObj.getDyn', cords, ck), 'logic.ai.AIOrder', 'csl')
    fb.op('JNotEq', a=b.field(co, 'phase'), b=b.const('i32', ACTION), offset='csl')
    fb.op('EnumIndex', dst=cix, value=b.field(co, 'type'))
    fb.op('JNotEq', a=cix, b=b.const('i32', MILITARY), offset='csl')
    ctt = b.field(co, 'targetType')
    fb.op('JNull', reg=ctt, offset='csl')
    fb.op('EnumIndex', dst=cix, value=ctt)
    fb.op('JNotEq', a=cix, b=b.const('i32', T_STRUCT), offset='csl')
    fb.op('Mov', dst=cte, src=b.cast(b.call('logic.ai.AIOrder.getTarget', co), 'ent.Entity'))
    fb.op('JNull', reg=cte, offset='csl')
    fb.op('Sub', dst=cdx, a=b.field(cte, 'posx'), b=cxp)
    fb.op('Sub', dst=cdy, a=b.field(cte, 'posy'), b=cyp)
    fb.op('Mul', dst=cdx, a=cdx, b=cdx)
    fb.op('Mul', dst=cdy, a=cdy, b=cdy)
    fb.op('Add', dst=cdx, a=cdx, b=cdy)
    fb.op('JSLte', a=cdx, b=b.const('f64', CAPS_MIN * CAPS_MIN), offset='csl')  # the capture's own fight
    fb.op('JSGt', a=cdx, b=b.const('f64', LOCAL * LOCAL), offset='csl')
    cu = b.field(co, 'units')
    fb.op('JNull', reg=cu, offset='csl')
    fb.op('Mov', dst=occ, src=zero)
    ca = _army_loop(fb, b, cu, b.field(cu, 'length'), cj, 'csu', 'csud')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ca, cte), b=b.const('f64', CAPL_R), offset='csu')
    fb.op('Call1', dst=p, fun=pw, arg0=ca)
    fb.op('Add', dst=occ, a=occ, b=p)
    fb.op('JAlways', offset='csu')
    fb.label('csud')
    fb.op('JSLte', a=occ, b=zero, offset='csl')
    fb.op('JSLt', a=occ, b=tot, offset='csl')
    # ... and the side fight's enemy doesn't outweigh the capture's holders: a relief stack is no side fight (Atreides'
    # Tabdah raid held at raw 0.03 vs 237k, then 384k arrived: 3 of 9 dead, 100% lost, match 2026-10-04 22:53)
    fb.op('JSGt', a=en, b=occ, offset='csl')
    fb.op('Bool', dst=csd, value=True)
    fb.op('Add', dst=bal, a=r, b=_ratio(fb, b, 0.01))
    fb.label('csdone')
    _give(rc, csd=csd)

def _rt_approach(rc):
    """Pick a refuge: armies walking to their siege under fire are no retreat (balance RETREAT + 0.01)."""
    (fb, cx, bal, r, en, zero, b, dx, cxp, dy, cyp, r2, ok, mission,) = _take(rc, 'fb cx bal r en zero b dx cxp dy cyp r2 ok mission')
    # approach under fire: no at-war army within CONTACT (only structures shoot) and every army of ours within FLEE_R
    # of the fight is on a Military order (walking to its siege): no retreat. Its cancel killed Fremen's split
    # Liberate of Ayn-mara 5 s after it started (raw 0 / en 0: none of ours yet within 80 of the turret's fight)
    apr = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=apr, value=False)
    fb.op('JSGt', a=bal, b=r, offset='apdone')
    fb.op('JSGt', a=en, b=zero, offset='apdone')
    arr6, alen6 = _my_armies(fb, b, 1, 'apdone')
    i6 = fb.reg(cx.t('i32'))
    a6 = _army_loop(fb, b, arr6, alen6, i6, 'apl', 'aphold')
    fb.op('Sub', dst=dx, a=b.field(a6, 'posx'), b=cxp)
    fb.op('Sub', dst=dy, a=b.field(a6, 'posy'), b=cyp)
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=dx, a=dx, b=dy)
    fb.op('JSGt', a=dx, b=r2, offset='apl')
    fb.op('Call2', dst=ok, fun=mission, arg0=1, arg1=a6)
    fb.op('JFalse', cond=ok, offset='apdone')  # one of ours there is on no mission: vanilla's call
    fb.op('JAlways', offset='apl')
    fb.label('aphold')
    fb.op('Bool', dst=apr, value=True)
    fb.op('Add', dst=bal, a=r, b=_ratio(fb, b, 0.01))
    fb.label('apdone')
    _give(rc, apr=apr)

def _rt_log(rc):
    """Log: the `retreat` row with the act the adjusted balance came to, then on to `end`."""
    (fb, raw, r, dm, zero, bal, b, cx, doom, csd, apr, triv, purs, sf, cxp, cyp, helpers, t, en,) = _take(rc, 'fb raw r dm zero bal b cx doom csd apr triv purs sf cxp cyp helpers t en')
    # log `retreat` when either the raw or the adjusted balance is at/below RETREAT (once per warzone per 5 s)
    fb.op('JSLte', a=raw, b=r, offset='lg')
    fb.op('JSGt', a=dm, b=zero, offset='lg')  # stranded armies present: log the hold
    fb.op('JSGt', a=bal, b=r, offset='end')
    fb.label('lg')
    _throttle(fb, b, cx, 'retreat', 0, 5, 'end')
    act = fb.reg(cx.t('String'))
    fb.op('Mov', dst=act, src=fb.string('hold'))
    fb.op('JSLte', a=dm, b=zero, offset='hold')
    fb.op('Mov', dst=act, src=fb.string('stranded'))
    fb.op('JFalse', cond=doom, offset='hold')
    fb.op('Mov', dst=act, src=fb.string('doomed'))  # held in the fight: the way home kills them
    fb.label('hold')
    fb.op('JFalse', cond=csd, offset='ncs')
    fb.op('Mov', dst=act, src=fb.string('capside'))
    fb.op('JAlways', offset='act')
    fb.label('ncs')
    fb.op('JFalse', cond=apr, offset='napr')
    fb.op('Mov', dst=act, src=fb.string('approach'))
    fb.op('JAlways', offset='act')
    fb.label('napr')
    fb.op('JSGt', a=bal, b=r, offset='act')
    fb.op('Mov', dst=act, src=fb.string('trivial'))  # no mission, nothing worth fighting
    fb.op('JTrue', cond=triv, offset='act')
    fb.op('Mov', dst=act, src=fb.string('pursuit'))  # no mission, no progress
    fb.op('JTrue', cond=purs, offset='act')
    fb.op('Mov', dst=act, src=fb.string('retreat'))
    fb.op('JNotEq', a=sf, b=zero, offset='act')
    fb.op('Mov', dst=act, src=fb.string('recall'))  # all short, none on a mission
    fb.label('act')
    wv, wd = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _wave_near(fb, b, cx, cxp, cyp, wv, wd)
    _log_ev(fb, b, cx, helpers, 'retreat', [('f', fb.get(1, 'kind')), ('act', act), ('raw%', raw), ('tf%', t),
                                            ('sf%', sf), ('adj%', bal), ('dm', dm), ('en', en), ('x', cxp),
                                            ('y', cyp), ('wave', wv), ('dB', wd)])
    fb.op('JAlways', offset='end')

def _rt_neutral(rc):
    """Gather (no enemy power, raw 1.0): the centroid and the neutral armies fighting there; a lost neutral fight goes to `dgo`."""
    (fb, b, cx, pw,) = _take(rc, 'fb b cx pw')
    # disengage: nothing with power left to fight (a harvester, an empty structure) and one of our armies there has
    # a Resupply order, none a Military one: balance 0 so vanilla pulls them out. Else micro keeps them shooting the
    # target while the order walks them home: Atreides off their aborted hunt kept attacking the F_Harvester at
    # balance 1.0 for 60 s (stop / go, supply falling, Fremen closing in)
    fb.label('nopow')
    nc = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=nc, offset='end')
    ncx, ncy = b.field(nc, 'x'), b.field(nc, 'y')
    ex, ey = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    dact = fb.reg(cx.t('String'))
    # neutral fight: the warzone counts no neutral power (raw 1.0), so a fight against Militia / Rebels / Renegades read
    # "nothing to lose" and every hold below (a mission there, a Defense, a campaign) left it to vanilla's checkUnits at ~5%
    # of the army's life (Harkonnen: 437 of 853 `odead` on the Resupply Move). Judge it as the fight it is: the neutral
    # armies fighting within FLEE_R of the centroid are the enemy, ours within FLEE_R the side; at or under RETREAT
    # (ours <= RETREAT x theirs) every hold is void and the balance is 0 (latch, vanilla's retreat + Resupply). A fight
    # above it keeps today's rules (a winning stack finishes the raiders)
    nen, nmy, np_ = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Mov', dst=nen, src=b.const('f64', 0))
    fb.op('Mov', dst=nmy, src=b.const('f64', 0))
    # what the neutral count rests on (row `retreat` act neutral; zeros on every other act): nn armies counted, the strongest one (nid, nbx /
    # nby, its power nbp, nfo 1 = its fighting target is an army of ours), our stack's centroid (nsx / nsy over nsn armies) and the strongest
    # one's distance to it (nsd). Killplan 20261218-000633: Hal-Al'fir en 214k vs my 130k, Qadlulah en 30k vs my 9.9k, while `fightb` b read
    # 2.7-4.8: were those neutrals fighting us, or a third party near the siege?
    nnn, nbp, nbx, nby, nsx, nsy, nsn, nsd, nfo = (fb.reg(cx.t('f64')) for _ in range(9))
    for r_ in (nnn, nbp, nbx, nby, nsx, nsy, nsn, nsd, nfo):
        fb.op('Mov', dst=r_, src=b.const('f64', 0))
    nid = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nid, src=b.const('i32', 0))
    nbe = fb.reg(cx.t('ent.Army'))
    fb.op('Null', dst=nbe)
    nsa = b.field(_state(fb, b, cx), 'armies')
    nln = b.field(nsa, 'length')
    ni = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ni, src=b.const('i32', 0))
    b.loop_head('nel')
    fb.op('JSGte', a=ni, b=nln, offset='neld')
    nx = b.cast(b.call('hl.types.ArrayObj.getDyn', nsa, ni), 'ent.Army')
    fb.op('Incr', dst=ni)
    fb.op('JNull', reg=nx, offset='nel')
    nxo = b.call('ent.Entity.get_owner', nx)
    fb.op('JNotNull', reg=nxo, offset='nel')  # neutral only
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', nx), offset='nel')
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', nx), offset='nel')
    _dist2(fb, b, nx, ncx, ncy, ex, ey)
    fb.op('JSGt', a=ex, b=b.const('f64', FLEE_R * FLEE_R), offset='nel')
    fb.op('Call1', dst=np_, fun=pw, arg0=nx)
    fb.op('Add', dst=nen, a=nen, b=np_)
    fb.op('Add', dst=nnn, a=nnn, b=b.const('f64', 1))
    fb.op('JSLte', a=np_, b=nbp, offset='nel')
    fb.op('Mov', dst=nbp, src=np_)
    fb.op('Mov', dst=nbe, src=nx)
    fb.op('JAlways', offset='nel')
    fb.label('neld')
    fb.op('JSLte', a=nen, b=b.const('f64', 0), offset='nwin')
    nar, nal = _my_armies(fb, b, 1, 'end')
    nj = fb.reg(cx.t('i32'))
    na = _army_loop(fb, b, nar, nal, nj, 'nol', 'nold')
    _dist2(fb, b, na, ncx, ncy, ex, ey)
    fb.op('JSGt', a=ex, b=b.const('f64', FLEE_R * FLEE_R), offset='nol')
    fb.op('Call1', dst=np_, fun=pw, arg0=na)
    fb.op('Add', dst=nmy, a=nmy, b=np_)
    fb.op('Add', dst=nsx, a=nsx, b=b.field(na, 'posx'))
    fb.op('Add', dst=nsy, a=nsy, b=b.field(na, 'posy'))
    fb.op('Add', dst=nsn, a=nsn, b=b.const('f64', 1))
    fb.op('JAlways', offset='nol')
    fb.label('nold')
    fb.op('JSLte', a=nmy, b=b.const('f64', 0), offset='nwin')  # none of ours there
    fb.op('Mul', dst=np_, a=nen, b=_ratio(fb, b, RETREAT))
    fb.op('JSGt', a=nmy, b=np_, offset='nwin')
    fb.op('Mov', dst=dact, src=fb.string('neutral'))
    fb.op('JNull', reg=nbe, offset='dgo')
    fb.op('Mov', dst=nid, src=b.cast(fb.get(nbe, '__uid'), 'i32'))
    fb.op('Mov', dst=nbx, src=b.field(nbe, 'posx'))
    fb.op('Mov', dst=nby, src=b.field(nbe, 'posy'))
    fb.op('SDiv', dst=nsx, a=nsx, b=nsn)  # nmy > 0: at least one of ours counted
    fb.op('SDiv', dst=nsy, a=nsy, b=nsn)
    fb.op('Sub', dst=ex, a=nbx, b=nsx)
    fb.op('Sub', dst=ey, a=nby, b=nsy)
    fb.op('Mul', dst=ex, a=ex, b=ex)
    fb.op('Mul', dst=ey, a=ey, b=ey)
    fb.op('Add', dst=ex, a=ex, b=ey)
    fb.op('Mov', dst=nsd, src=b.call('hxd.$Math.sqrt', ex))
    nft = b.call('ent.Entity.getFightingTarget', nbe)
    fb.op('JNull', reg=nft, offset='dgo')
    nfo_o = b.call('ent.Entity.get_owner', nft)
    fb.op('JNull', reg=nfo_o, offset='dgo')
    fb.op('JNotEq', a=nfo_o, b=1, offset='dgo')  # 1: the faction (reg 1) whose armies fight
    fb.op('Mov', dst=nfo, src=b.const('f64', 1))
    fb.op('JAlways', offset='dgo')
    _give(rc, dact=dact, ex=ex, ey=ey, ncx=ncx, ncy=ncy, nen=nen, nmy=nmy, nnn=nnn, nbp=nbp, nbx=nbx, nby=nby, nsx=nsx,
          nsy=nsy, nsd=nsd, nfo=nfo, nid=nid)

def _rt_orders(rc):
    """Gather: our armies there by order (`rsp` Resupply, `oth` another order, `dfn` Defense); a mission there ends it."""
    (fb, cx, b, ex, ncx, ey, ncy, ok, mission,) = _take(rc, 'fb cx b ex ncx ey ncy ok mission')
    fb.label('nwin')
    rsp = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=rsp, value=False)
    oth = fb.reg(cx.t('bool'))  # one of ours there on another order (Discovery, Investigate, Defense, Patrol, ...)
    fb.op('Bool', dst=oth, value=False)
    dfn = fb.reg(cx.t('bool'))  # one of ours there on a Defense order
    fb.op('Bool', dst=dfn, value=False)
    oix = fb.reg(cx.t('i32'))
    arr5, alen5 = _my_armies(fb, b, 1, 'end')
    i5 = fb.reg(cx.t('i32'))
    a5 = _army_loop(fb, b, arr5, alen5, i5, 'npl', 'npdone')
    fb.op('Sub', dst=ex, a=b.field(a5, 'posx'), b=ncx)
    fb.op('Sub', dst=ey, a=b.field(a5, 'posy'), b=ncy)
    fb.op('Mul', dst=ex, a=ex, b=ex)
    fb.op('Mul', dst=ey, a=ey, b=ey)
    fb.op('Add', dst=ex, a=ex, b=ey)
    fb.op('JSGt', a=ex, b=b.const('f64', FLEE_R * FLEE_R), offset='npl')
    fb.op('Call2', dst=ok, fun=mission, arg0=1, arg1=a5)
    fb.op('JTrue', cond=ok, offset='end')  # a hunt / siege / raid there: its own rules decide
    o5 = fb.reg(cx.t('logic.ai.AIOrder'))
    _order_of(fb, b, cx, 1, a5, o5, 'npl')  # the live order holding it (Unit.aiOrder is never maintained)
    u5 = b.field(o5, 'units')
    fb.op('JNull', reg=u5, offset='npl')
    fb.op('JSLte', a=b.field(u5, 'length'), b=b.const('i32', 0), offset='npl')
    fb.op('EnumIndex', dst=oix, value=b.field(o5, 'type'))
    fb.op('JEq', a=oix, b=b.const('i32', RESUPPLY), offset='nprs')
    fb.op('Bool', dst=oth, value=True)
    fb.op('JNotEq', a=oix, b=b.const('i32', DEFENSE), offset='npl')
    fb.op('Bool', dst=dfn, value=True)
    fb.op('JAlways', offset='npl')
    fb.label('nprs')
    fb.op('Bool', dst=rsp, value=True)
    fb.op('JAlways', offset='npl')
    fb.label('npdone')
    _give(rc, dfn=dfn, oth=oth, rsp=rsp)

def _rt_defense(rc):
    """Gather: our Defense orders at a structure near the fight, and Military orders engaged there."""
    (b, fb, cx, ex, ncx, ey, ncy, dfn,) = _take(rc, 'b fb cx ex ncx ey ncy dfn')
    # ... or a Defense order of ours (with armies, wherever they stand: the one walking in is not in the warzone yet)
    # for a structure within FLEE_R of this fight (Smugglers' 1-army Defense cancelled 168 times from 20:51 while
    # retreating armies stood at the fight, match 2026-10-04 20:27)
    dords = b.field(b.field(b.field(1, 'aiController'), 'aiOrders'), 'orders')
    fb.op('JNull', reg=dords, offset='dfo_end')
    dk, dtx = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=dk, src=b.field(dords, 'length'))
    b.loop_head('dfo')
    fb.op('JSLte', a=dk, b=b.const('i32', 0), offset='dfo_end')
    fb.op('Sub', dst=dk, a=dk, b=b.const('i32', 1))
    dor = b.as_a(b.call('hl.types.ArrayObj.getDyn', dords, dk), 'logic.ai.AIOrder', 'dfo')
    dot = b.field(dor, 'type')
    fb.op('EnumIndex', dst=dtx, value=dot)
    fb.op('JNotEq', a=dtx, b=b.const('i32', MILITARY), offset='dfo_df')
    # ... or a Military order of ours engaged there (Engage / Action on a target within LOCAL of this fight), whatever
    # its armies read per army: Atreides' 7-army Pillage of Tabdalus at order balance 12 was cut off by `disengage`
    # (a resupplying army stood near, the raid's armies weren't matched; match 2026-10-23 22:01)
    fb.op('JSLt', a=b.field(dor, 'phase'), b=b.const('i32', REGROUP + 1), offset='dfo')
    dmt0 = b.call('logic.ai.AIOrder.getTarget', dor)
    dmt = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=dmt, src=b.cast(fb.dyn(dmt0), 'ent.Entity'))
    fb.op('JNotNull', reg=dmt, offset='dfo_t')
    # a contest hunt (ArmyFight on an army group: no structure target) stands for the village it defends (map `hcon`):
    # Harkonnen's 7-army contest of Arklon (210k vs 150k) was cut off 6 s after its start while its armies walked in,
    # then fed one by one into the 266k there (match 2026-10-24 00:40, 34:46)
    dcv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'hcon'), fb.dyn(dor))
    fb.op('JNull', reg=dcv, offset='dfo')
    fb.op('Mov', dst=dmt, src=b.cast(dcv, 'ent.Entity'))
    fb.op('JNull', reg=dmt, offset='dfo')
    fb.label('dfo_t')
    fb.op('JNull', reg=b.field(dor, 'units'), offset='dfo')
    fb.op('JSLte', a=b.field(b.field(dor, 'units'), 'length'), b=b.const('i32', 0), offset='dfo')
    fb.op('Sub', dst=ex, a=b.field(dmt, 'posx'), b=ncx)
    fb.op('Sub', dst=ey, a=b.field(dmt, 'posy'), b=ncy)
    fb.op('Mul', dst=ex, a=ex, b=ex)
    fb.op('Mul', dst=ey, a=ey, b=ey)
    fb.op('Add', dst=ex, a=ex, b=ey)
    fb.op('JSLte', a=ex, b=b.const('f64', LOCAL * LOCAL), offset='end')  # our mission there: its own rules decide
    fb.op('JAlways', offset='dfo')
    fb.label('dfo_df')
    fb.op('JNotEq', a=dtx, b=b.const('i32', DEFENSE), offset='dfo')
    dou = b.field(dor, 'units')
    fb.op('JNull', reg=dou, offset='dfo')
    fb.op('JSLte', a=b.field(dou, 'length'), b=b.const('i32', 0), offset='dfo')
    dst_ = fb.reg(cx.t('ent.Entity'))
    fb.op('EnumField', dst=dst_, value=dot, construct=DEFENSE, field=0)
    fb.op('JNull', reg=dst_, offset='dfo')
    fb.op('Sub', dst=ex, a=b.field(dst_, 'posx'), b=ncx)
    fb.op('Sub', dst=ey, a=b.field(dst_, 'posy'), b=ncy)
    fb.op('Mul', dst=ex, a=ex, b=ex)
    fb.op('Mul', dst=ey, a=ey, b=ey)
    fb.op('Add', dst=ex, a=ex, b=ey)
    fb.op('JSGt', a=ex, b=b.const('f64', FLEE_R * FLEE_R), offset='dfo')
    fb.op('Bool', dst=dfn, value=True)
    fb.label('dfo_end')

def _rt_campaign(rc):
    """Pick a refuge: a base-campaign capture or raze of ours there decides by its own rules (`end`)."""
    (b, fb, cx, ncx, ncy, ex, ey,) = _take(rc, 'b fb cx ncx ncy ex ey')
    # a campaign capture or raze of ours there (rules/bkcamp: its armies have no order, so `mission` / the Military
    # test don't see them): its own rules decide (match 73: Fremen's foothold capture of Sadnih was pulled out twice
    # when vanilla's Resupply took 4 of its armies). Capture: our capture village (bkstate FOOT_ANNEX) within LOCAL of
    # the fight, its pack launched within BC_FF_GO_T s (FOOT_GO); raze: ours live (RAZE_ACT within BK_DR_LIVE s) and
    # the campaign base within BK_BAL_R
    cgt = b.field(_state(fb, b, cx), 'time')
    cgv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(1))
    fb.op('JNull', reg=cgv, offset='cg_rz')
    cge = fb.reg(cx.t('ent.Entity'))
    fb.op('SafeCast', dst=cge, src=cgv)
    fb.op('JNull', reg=cge, offset='cg_rz')
    _dist2(fb, b, cge, ncx, ncy, ex, ey)
    fb.op('JSGt', a=ex, b=b.const('f64', LOCAL * LOCAL), offset='cg_rz')
    cgq = _age(fb, b, cx, _global_map(fb, b, cx, bks.FOOT_GO), cge, cgt, 'cg_rz')
    fb.op('JSLte', a=cgq, b=b.const('f64', BC_FF_GO_T), offset='end')
    fb.label('cg_rz')
    cgl = _bk_target(fb, b, cx, 1, 'cg_d')
    cgbe = bks.camp_base(fb, b, cx, 1, cgl, 'cg_d')  # the campaign base this faction is bound to
    _dist2(fb, b, cgbe, ncx, ncy, ex, ey)
    fb.op('JSGt', a=ex, b=b.const('f64', BK_BAL_R * BK_BAL_R), offset='cg_d')
    cgr = _age(fb, b, cx, _global_map(fb, b, cx, bks.RAZE_ACT), 1, cgt, 'cg_d')
    fb.op('JSLte', a=cgr, b=b.const('f64', BK_DR_LIVE), offset='end')
    fb.label('cg_d')

def _rt_disengage(rc):
    """Act: disengage / trespass pick the act, balance 0, latch it and log `retreat`; closes the main try."""
    (fb, dact, dfn, rsp, oth, cx, b, ncx, ncy, bal, zforce, helpers, raw, nen, nmy, guard, nnn, nbp, nbx, nby, nsx, nsy, nsd, nfo, nid,) = _take(rc, 'fb dact dfn rsp oth cx b ncx ncy bal zforce helpers raw nen nmy guard nnn nbp nbx nby nsx nsy nsd nfo nid')
    fb.op('Mov', dst=dact, src=fb.string('disengage'))
    # a Defense of ours there (vs rebels / raiders: no power counted, raw 1.0) fights on: one healing army there made
    # it retreat every tick, checkStructures re-sent the rest (Harkonnen at Fa-nit vs Rebels, 85 Defense cancel /
    # re-order cycles from 19:29, match 2026-10-04 19:36)
    fb.op('JTrue', cond=dfn, offset='end')
    fb.op('JTrue', cond=rsp, offset='dgo')
    # trespass only for armies without an order there: a Discovery / Investigate / Defense trip that brushes an enemy
    # building has its own gates, and cancelling it would re-launch it (a cancel / relaunch loop)
    fb.op('JTrue', cond=oth, offset='end')
    # trespass: the same on an at-war faction's zone with no order at all: micro walks orderless armies from one
    # structure to the next (turrets read 0 power), nothing to capture without an order. Smugglers' 9 armies, worm-held
    # after their contest chase, attacked their way from Hal-Al'mon to 30 from Carthag and lost the fight there
    gs2 = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gs2, **{'global': cx.global_of('$Game')})
    nworld = b.field(b.field(gs2, 'inst'), 'world')
    fb.op('JNull', reg=nworld, offset='end')
    nz = b.call('world.World.getZoneAt', nworld, ncx, ncy)
    fb.op('JNull', reg=nz, offset='end')
    zo = b.field(nz, 'owner')
    fb.op('JNull', reg=zo, offset='end')
    fb.op('JEq', a=zo, b=1, offset='end')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), 1, zo), offset='end')
    fb.op('Mov', dst=dact, src=fb.string('trespass'))
    fb.label('dgo')
    fb.op('Mov', dst=bal, src=b.const('f64', 0))
    fb.op('Bool', dst=zforce, value=True)
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, 'rlatch', 1), fb.dyn(0),
           fb.dyn(b.field(_state(fb, b, cx), 'time')))  # the latch above
    _throttle(fb, b, cx, 'retreat', 0, 5, 'end')
    wv2, wd2 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _wave_near(fb, b, cx, ncx, ncy, wv2, wd2)
    _log_ev(fb, b, cx, helpers, 'retreat', [('f', fb.get(1, 'kind')), ('act', dact), ('raw%', raw),
                                            ('adj%', bal), ('x', ncx), ('y', ncy), ('wave', wv2), ('dB', wd2),
                                            ('en', nen), ('my', nmy), ('nn', nnn), ('nid', fb.dyn(nid)), ('nbp', nbp), ('nbx', nbx),
                                            ('nby', nby), ('nsx', nsx), ('nsy', nsy), ('nsd', nsd), ('nfo', nfo)])
    fb.label('end')
    fb.end_try(guard)

def _rt_strike(rc):
    """Judge: strike cap, a sietch / renegade garrison the warzone doesn't count; logs `sbal`."""
    (fb, b, cx, bal, helpers, raw,) = _take(rc, 'fb b cx bal helpers raw')
    # strike: the warzone balance doesn't see a sietch / renegade garrison (Harkonnen at Tabmah: raw 1.0 "no enemy"
    # while the order balance read 0.74 and 8 armies fell to 3 in 30 s): within SITE_WZ_R of such a target of our
    # Military order in Action, the balance is at most that order's live balance (vanilla getOrderPowerBalance:
    # counts the living defenders; no terrain / supply factor). Logs `sbal` when it lowers the balance
    g1 = fb.try_()
    ctl = b.field(1, 'aiController')
    fb.op('JNull', reg=ctl, offset='sb_end')
    aiu = b.field(ctl, 'aiUnits')
    fb.op('JNull', reg=aiu, offset='sb_end')
    sords = b.field(b.field(ctl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=sords, offset='sb_end')
    sc = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=sc, offset='sb_end')
    scx, scy = b.field(sc, 'x'), b.field(sc, 'y')
    sk, sx = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    sdx, sdy, ob = (fb.reg(cx.t('f64')) for _ in range(3))
    sse = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=sk, src=b.field(sords, 'length'))
    b.loop_head('sbl')
    fb.op('JSLte', a=sk, b=b.const('i32', 0), offset='sb_end')
    fb.op('Sub', dst=sk, a=sk, b=b.const('i32', 1))
    so = b.as_a(b.call('hl.types.ArrayObj.getDyn', sords, sk), 'logic.ai.AIOrder', 'sbl')
    fb.op('JNotEq', a=b.field(so, 'phase'), b=b.const('i32', ACTION), offset='sbl')
    fb.op('EnumIndex', dst=sx, value=b.field(so, 'type'))
    fb.op('JNotEq', a=sx, b=b.const('i32', MILITARY), offset='sbl')
    stt = b.field(so, 'targetType')
    fb.op('JNull', reg=stt, offset='sbl')
    fb.op('EnumIndex', dst=sx, value=stt)
    fb.op('JNotEq', a=sx, b=b.const('i32', T_STRUCT), offset='sbl')
    stg = b.call('logic.ai.AIOrder.getTarget', so)
    sst = b.as_a(stg, 'ent.Structure', 'sbl')
    _strong_site(fb, b, sst, 'sb_site')
    fb.op('JAlways', offset='sbl')
    fb.label('sb_site')
    fb.op('Mov', dst=sse, src=sst)
    fb.op('Sub', dst=sdx, a=b.field(sse, 'posx'), b=scx)
    fb.op('Sub', dst=sdy, a=b.field(sse, 'posy'), b=scy)
    fb.op('Mul', dst=sdx, a=sdx, b=sdx)
    fb.op('Mul', dst=sdy, a=sdy, b=sdy)
    fb.op('Add', dst=sdx, a=sdx, b=sdy)
    fb.op('JSGt', a=sdx, b=b.const('f64', SITE_WZ_R * SITE_WZ_R), offset='sbl')
    # ... and this fight is the strike's: one of its armies within FLEE_R of the centroid (a defense fight at our
    # village next to the sietch, Ashrekh 50 from Tabmah, isn't judged by the strike)
    sun = b.field(so, 'units')
    fb.op('JNull', reg=sun, offset='sbl')
    su = _army_loop(fb, b, sun, b.field(sun, 'length'), sx, 'sbu', 'sbl')
    fb.op('Sub', dst=sdx, a=b.field(su, 'posx'), b=scx)
    fb.op('Sub', dst=sdy, a=b.field(su, 'posy'), b=scy)
    fb.op('Mul', dst=sdx, a=sdx, b=sdx)
    fb.op('Mul', dst=sdy, a=sdy, b=sdy)
    fb.op('Add', dst=sdx, a=sdx, b=sdy)
    fb.op('JSGt', a=sdx, b=b.const('f64', FLEE_R * FLEE_R), offset='sbu')
    fb.op('Mov', dst=ob, src=b.call('logic.ai.AIUnits.getOrderPowerBalance', aiu, so))
    # 0 = vanilla's "no units / no zone" answer, not a lost fight
    fb.op('JSLte', a=ob, b=b.const('f64', 0), offset='sbl')
    fb.op('JSGte', a=ob, b=bal, offset='sbl')
    fb.op('Mov', dst=bal, src=ob)
    _throttle(fb, b, cx, 'sbal', so, 5, 'sbl')
    _log_ev(fb, b, cx, helpers, 'sbal', [('f', fb.get(1, 'kind')), ('tgt', sst), ('raw%', raw), ('ob%', ob),
                                         ('x', scx), ('y', scy)])
    fb.op('JAlways', offset='sbl')
    fb.label('sb_end')
    fb.end_try(g1)

def _rt_bkbal(rc):
    """Judge: a Military siege order of ours near the fight sets the balance to its live balance; logs `bkbal`."""
    (fb, zforce, b, cx, bal, helpers, raw,) = _take(rc, 'fb zforce b cx bal helpers raw')
    # base Raze (the base-kill campaign): a fight within BK_BAL_R of the main base our Military Raze order in Engage /
    # Action targets, with one of its armies within FLEE_R of the centroid, takes at least that order's live balance
    # (vanilla getOrderPowerBalance: all its armies vs the defenders, the base included), up or down. The first armies
    # to arrive fought alone at raw 0.03 and the retreat cancelled Fremen's 18-army Raze of Arrakeen while the order
    # stood at 5.6 : 1 (match 36). Logs `bkbal`
    g3 = fb.try_()
    fb.op('JTrue', cond=zforce, offset='kb_end')
    kctl = b.field(1, 'aiController')
    fb.op('JNull', reg=kctl, offset='kb_end')
    kaiu = b.field(kctl, 'aiUnits')
    fb.op('JNull', reg=kaiu, offset='kb_end')
    kords = b.field(b.field(kctl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=kords, offset='kb_end')
    kc = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=kc, offset='kb_end')
    kcx, kcy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=kcx, src=b.field(kc, 'x'))
    fb.op('Mov', dst=kcy, src=b.field(kc, 'y'))
    kk, kx = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    kdx, kdy, kob = (fb.reg(cx.t('f64')) for _ in range(3))
    kse = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=kk, src=b.field(kords, 'length'))
    b.loop_head('kbl')
    fb.op('JSLte', a=kk, b=b.const('i32', 0), offset='kb_end')
    fb.op('Sub', dst=kk, a=kk, b=b.const('i32', 1))
    ko = b.as_a(b.call('hl.types.ArrayObj.getDyn', kords, kk), 'logic.ai.AIOrder', 'kbl')
    fb.op('JSLt', a=b.field(ko, 'phase'), b=b.const('i32', ACTION - 1), offset='kbl')
    fb.op('JSGt', a=b.field(ko, 'phase'), b=b.const('i32', ACTION), offset='kbl')
    fb.op('EnumIndex', dst=kx, value=b.field(ko, 'type'))
    fb.op('JNotEq', a=kx, b=b.const('i32', MILITARY), offset='kbl')
    # any siege order of ours on a structure (user 2026-10-25: Atreides' Pillage of Arsnin at order balance 2.0 was
    # cancelled by a fight at the village reading 0.58 x terrain 0.8 = 0.46, no enemy army there: the warzone sees
    # the village's turrets / militia but not the rest of the order; the armies then idled in enemy land)
    ktt = b.field(ko, 'targetType')
    fb.op('JNull', reg=ktt, offset='kbl')
    fb.op('EnumIndex', dst=kx, value=ktt)
    fb.op('JNotEq', a=kx, b=b.const('i32', T_STRUCT), offset='kbl')
    kst = b.as_a(b.call('logic.ai.AIOrder.getTarget', ko), 'ent.Structure', 'kbl')
    fb.op('Mov', dst=kse, src=kst)
    krr = fb.reg(cx.t('f64'))
    kmbf = fb.reg(cx.t('bool'))  # a main base: two-sided; a village: raise only (review 2026-10-25)
    fb.op('Bool', dst=kmbf, value=False)
    fb.op('Mov', dst=krr, src=b.const('f64', SITE_WZ_R * SITE_WZ_R))  # a village / site: the fight at it
    kow = b.call('ent.Entity.get_owner', kse)
    fb.op('JNull', reg=kow, offset='kb_v')
    # any main base of its owner, not only get_mainBase (a second Corrino main base read as a village)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', kst), offset='kb_v')
    fb.op('Mov', dst=krr, src=b.const('f64', BK_BAL_R * BK_BAL_R))  # a main base: its guns reach far
    fb.op('Bool', dst=kmbf, value=True)
    fb.op('JAlways', offset='kb_r')
    fb.label('kb_v')
    # a village: in Action only (in Engage the order counts armies still walking in), never a sietch / renegade base
    # (`sbal` above caps those at the order balance on purpose), never over a deliberate 0 (trespass / disengage /
    # pursuit / trivial / recall pulls)
    fb.op('JNotEq', a=b.field(ko, 'phase'), b=b.const('i32', ACTION), offset='kbl')
    _strong_site(fb, b, kst, 'kbl')
    fb.op('JSLte', a=bal, b=b.const('f64', 0), offset='kb_end')
    fb.label('kb_r')
    fb.op('Sub', dst=kdx, a=b.field(kse, 'posx'), b=kcx)
    fb.op('Sub', dst=kdy, a=b.field(kse, 'posy'), b=kcy)
    fb.op('Mul', dst=kdx, a=kdx, b=kdx)
    fb.op('Mul', dst=kdy, a=kdy, b=kdy)
    fb.op('Add', dst=kdx, a=kdx, b=kdy)
    fb.op('JSGt', a=kdx, b=krr, offset='kbl')
    kun = b.field(ko, 'units')
    fb.op('JNull', reg=kun, offset='kbl')
    ku = _army_loop(fb, b, kun, b.field(kun, 'length'), kx, 'kbu', 'kbl')
    fb.op('Sub', dst=kdx, a=b.field(ku, 'posx'), b=kcx)
    fb.op('Sub', dst=kdy, a=b.field(ku, 'posy'), b=kcy)
    fb.op('Mul', dst=kdx, a=kdx, b=kdx)
    fb.op('Mul', dst=kdy, a=kdy, b=kdy)
    fb.op('Add', dst=kdx, a=kdx, b=kdy)
    fb.op('JSGt', a=kdx, b=b.const('f64', BK_BAL_NEAR * BK_BAL_NEAR), offset='kbu')
    fb.op('Mov', dst=kob, src=b.call('logic.ai.AIUnits.getOrderPowerBalance', kaiu, ko))
    # two-sided (match 40: Fremen's Razes fought on at local raw 2-7 while the base's own guns, which the warzone
    # doesn't count, took the order from 0.85 to 0.003: 18 of 24 armies dead): the order's balance is the fight's
    fb.op('JSLte', a=kob, b=b.const('f64', 0), offset='kb_end')  # 0 = vanilla's "no units / no zone"
    fb.op('JTrue', cond=kmbf, offset='kb_set')
    fb.op('JSLte', a=kob, b=bal, offset='kb_end')  # a village: raise only
    fb.label('kb_set')
    fb.op('Mov', dst=bal, src=kob)
    _throttle(fb, b, cx, 'bkbal', ko, 5, 'kb_end')
    _log_ev(fb, b, cx, helpers, 'bkbal', [('f', fb.get(1, 'kind')), ('tgt', kst), ('raw%', raw), ('ob%', kob),
                                          ('x', kcx), ('y', kcy)])
    fb.label('kb_end')
    fb.end_try(g3)

def _rt_sinc(rc):
    """Judge: a running siege of an at-war village whose side can't hold once the owner's force arrives leaves as one; logs `sinc`."""
    (fb, zforce, b, cx, bal, helpers, raw,) = _take(rc, 'fb zforce b cx bal helpers raw')
    # incoming force (govlead 065454, g1070-1410: Fremen's 11-army Liberate of Tuo-Al'mah read local b 6-88, the warzone raw
    # 100 / adj 900-5800 (village militia only), until Atreides' home blob (12 armies, 528k) walked in from 235 away: 7 armies
    # fled one by one, 13 -> 5 Fremen, the order cancelled with 3 left). The warzone sees only who stands in it. A Military
    # siege order of ours in Action on an at-war village (not a main base / sietch: their own rules) within SITE_WZ_R of the
    # fight, one of its armies within BK_BAL_NEAR, is judged by the battle forecast (rules/forecast.py) over SIEGE_INC_T: its
    # own armies in full vs the owner's armies that can come (seen, remembered, or assumed at its main base), turrets and
    # militia. Below SIEGE_KEEP_BAR the fight reads 0 and the latch holds it (every army of the siege leaves in the same
    # ticks, vanilla's retreat then cancels the order: no piecemeal flight into the arriving stack); above it the siege
    # stays, however the local balance reads. The launch gate (siege.py 1d) judges the same measure over the whole window
    # at SIEGE_FC_ENTER, so a siege that passed it is not cut by this one unless the other side grew. Logs `sinc`
    g7 = fb.try_()
    fb.op('JTrue', cond=zforce, offset='si_end')
    fb.op('JSLte', a=bal, b=b.const('f64', 0), offset='si_end')
    sctl = b.field(1, 'aiController')
    fb.op('JNull', reg=sctl, offset='si_end')
    sords = b.field(b.field(sctl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=sords, offset='si_end')
    sc = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=sc, offset='si_end')
    scx, scy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=scx, src=b.field(sc, 'x'))
    fb.op('Mov', dst=scy, src=b.field(sc, 'y'))
    sk, sx = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    sdx, sdy, sfc = (fb.reg(cx.t('f64')) for _ in range(3))
    sse = fb.reg(cx.t('ent.Entity'))
    sT = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sT, src=b.const('f64', SIEGE_INC_T))
    sdef = fb.reg(cx.t('bool'))  # attack False: a keep judgement leaves no launch record (forecast.py `sfo` ...)
    fb.op('Bool', dst=sdef, value=False)
    fb.op('Mov', dst=sk, src=b.field(sords, 'length'))
    b.loop_head('sil')
    fb.op('JSLte', a=sk, b=b.const('i32', 0), offset='si_end')
    fb.op('Sub', dst=sk, a=sk, b=b.const('i32', 1))
    so = b.as_a(b.call('hl.types.ArrayObj.getDyn', sords, sk), 'logic.ai.AIOrder', 'sil')
    fb.op('JNotEq', a=b.field(so, 'phase'), b=b.const('i32', ACTION), offset='sil')
    fb.op('EnumIndex', dst=sx, value=b.field(so, 'type'))
    fb.op('JNotEq', a=sx, b=b.const('i32', MILITARY), offset='sil')
    stt = b.field(so, 'targetType')
    fb.op('JNull', reg=stt, offset='sil')
    fb.op('EnumIndex', dst=sx, value=stt)
    fb.op('JNotEq', a=sx, b=b.const('i32', T_STRUCT), offset='sil')
    sst = b.as_a(b.call('logic.ai.AIOrder.getTarget', so), 'ent.Structure', 'sil')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', sst), offset='sil')
    _strong_site(fb, b, sst, 'sil')
    sow = b.call('ent.Entity.get_owner', sst)
    fb.op('JNull', reg=sow, offset='sil')  # neutral: no owner's armies to come
    fb.op('JEq', a=sow, b=1, offset='sil')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), 1, sow), offset='sil')
    fb.op('Mov', dst=sse, src=sst)
    fb.op('Sub', dst=sdx, a=b.field(sse, 'posx'), b=scx)
    fb.op('Sub', dst=sdy, a=b.field(sse, 'posy'), b=scy)
    fb.op('Mul', dst=sdx, a=sdx, b=sdx)
    fb.op('Mul', dst=sdy, a=sdy, b=sdy)
    fb.op('Add', dst=sdx, a=sdx, b=sdy)
    fb.op('JSGt', a=sdx, b=b.const('f64', SITE_WZ_R * SITE_WZ_R), offset='sil')
    sun = b.field(so, 'units')
    fb.op('JNull', reg=sun, offset='sil')
    su = _army_loop(fb, b, sun, b.field(sun, 'length'), sx, 'siu', 'sil')
    fb.op('Sub', dst=sdx, a=b.field(su, 'posx'), b=scx)
    fb.op('Sub', dst=sdy, a=b.field(su, 'posy'), b=scy)
    fb.op('Mul', dst=sdx, a=sdx, b=sdx)
    fb.op('Mul', dst=sdy, a=sdy, b=sdy)
    fb.op('Add', dst=sdx, a=sdx, b=sdy)
    fb.op('JSGt', a=sdx, b=b.const('f64', BK_BAL_NEAR * BK_BAL_NEAR), offset='siu')
    _throttle(fb, b, cx, 'sinc', so, SINC_T, 'sil')
    # the siege's own armies in full (committed), against everything that can be there within SIEGE_INC_T
    fb.op('CallN', dst=sfc, fun=helpers['forecast'], args=[1, sse, sT, sdef, sun])
    fb.op('JSGte', a=sfc, b=_ratio(fb, b, SIEGE_KEEP_BAR), offset='sil')
    fb.op('Mov', dst=bal, src=b.const('f64', 0))
    fb.op('Bool', dst=zforce, value=True)
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, 'rlatch', 1), fb.dyn(0),
           fb.dyn(b.field(_state(fb, b, cx), 'time')))  # the latch: _rt_latch holds this fight at 0 for RETREAT_LATCH_T s
    _log_ev(fb, b, cx, helpers, 'sinc', [('f', fb.get(1, 'kind')), ('tgt', sst), ('raw%', raw), ('fc%', sfc),
                                         ('n', fb.dyn(b.field(sun, 'length'))), ('x', scx), ('y', scy)])
    fb.label('si_end')
    fb.end_try(g7)

def _rt_march(rc):
    """Judge: a fight with one of our protected marchers in it counts the whole march stack (raise only); logs `mbal`."""
    (fb, zforce, b, cx, pw, bal, helpers, raw, tot, r,) = _take(rc, 'fb zforce b cx pw bal helpers raw tot r')
    # march stack (killplan 020953, go 2380: Smugglers' 10 marchers walked 100-135 long, the front half met Atreides' 346k at
    # raw 0.74 x 0.8 = 0.59 and fled army by army (`bcmem loss flee`) while the rear half, 736k with it, marched into the same
    # fight alone; the warzone balance counts only the armies within FLEE_R). The base kill is a plow-through: a fight with
    # one of our go's marchers (bkstate.march_member) in it also counts our marchers and the plan partners' within
    # MARCH_JOIN_R of the centroid, who are walking the same route: balance x (tot + they) / tot, raise only, never over a
    # deliberate 0. A stack that holds this way is announced to the go (`mfx` / `mfy` / `mft`, go.py): its marchers in reach
    # walk to the fight. Logs `mbal`
    g6 = fb.try_()
    zero = b.const('f64', 0)
    fb.op('JTrue', cond=zforce, offset='mb_end')
    fb.op('JSGt', a=bal, b=r, offset='mb_end')
    fb.op('JSLte', a=bal, b=zero, offset='mb_end')
    fb.op('JSLte', a=tot, b=zero, offset='mb_end')
    fb.op('JNull', reg=0, offset='mb_end')
    fb.op('JNull', reg=1, offset='mb_end')
    mc = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=mc, offset='mb_end')
    mcx, mcy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=mcx, src=b.field(mc, 'x'))
    fb.op('Mov', dst=mcy, src=b.field(mc, 'y'))
    mar = b.field(_state(fb, b, cx), 'armies')
    fb.op('JNull', reg=mar, offset='mb_end')
    mhere, mn = fb.reg(cx.t('bool')), fb.reg(cx.t('i32'))
    fb.op('Bool', dst=mhere, value=False)
    fb.op('Int', dst=mn, ptr=cx.code.add_i32(0).value)
    mext, mp, mdx, mdy = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=mext, src=zero)
    mk = fb.reg(cx.t('i32'))
    mo = fb.reg(cx.t('ent.Faction'))
    ma = _army_loop(fb, b, mar, b.field(mar, 'length'), mk, 'mbl', 'mbd')
    fb.op('JNotNull', reg=b.field(ma, 'harvestComponent'), offset='mbl')
    fb.op('Mov', dst=mo, src=b.call('ent.Entity.get_owner', ma))
    fb.op('JNull', reg=mo, offset='mbl')
    fb.op('JEq', a=mo, b=1, offset='mb_own')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), 1, mo), offset='mbl')
    _bk_partner(fb, b, cx, 1, mo, 'mb_own')
    fb.op('JAlways', offset='mbl')
    fb.label('mb_own')
    bks.march_member(fb, b, cx, ma, 'mb_m', 'mbl')
    fb.label('mb_m')
    _dist2(fb, b, ma, mcx, mcy, mdx, mdy)
    fb.op('JSGt', a=mdx, b=b.const('f64', MARCH_JOIN_R * MARCH_JOIN_R), offset='mbl')
    fb.op('JSGt', a=mdx, b=b.const('f64', FLEE_R * FLEE_R), offset='mb_far')
    fb.op('JNotEq', a=mo, b=1, offset='mbl')  # inside the warzone: vanilla's balance has it; ours marks the fight as the march's
    fb.op('Bool', dst=mhere, value=True)
    fb.op('JAlways', offset='mbl')
    fb.label('mb_far')
    fb.op('Call1', dst=mp, fun=pw, arg0=ma)
    fb.op('Add', dst=mext, a=mext, b=mp)
    fb.op('Incr', dst=mn)
    fb.op('JAlways', offset='mbl')
    fb.label('mbd')
    fb.op('JFalse', cond=mhere, offset='mb_end')
    fb.op('JSLte', a=mext, b=zero, offset='mb_end')
    mnew = fb.reg(cx.t('f64'))
    fb.op('Add', dst=mnew, a=tot, b=mext)
    fb.op('SDiv', dst=mnew, a=mnew, b=tot)
    # the engine's balance is not linear in the power sum: `HPowerScore.computeAgainst` = (sum potential) x (sum health) x
    # count^ArmyLengthFactor, so equal armies scale as n^(2 + 1.8) (MARCH_LAW): a stack 1.4 x the armies in the zone is 3.5 x
    # the balance, not 1.4 x (killplan 043714 g1566: raw 23 with ~10 of 14 Fremen armies in the zone vs Atreides' 14)
    fb.op('Mov', dst=mnew, src=b.call('hxd.$Math.pow', mnew, b.const('f64', MARCH_LAW)))
    fb.op('Mul', dst=mnew, a=mnew, b=bal)
    madj = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=madj, src=bal)
    fb.op('Mov', dst=bal, src=mnew)
    fb.op('JSLte', a=bal, b=r, offset='mb_log')  # still losing as a stack: nobody is called in
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'mfx'), fb.dyn(1), fb.dyn(mcx))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'mfy'), fb.dyn(1), fb.dyn(mcy))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'mft'), fb.dyn(1), fb.dyn(b.field(_state(fb, b, cx), 'time')))
    fb.label('mb_log')
    _throttle(fb, b, cx, 'mbal', 0, 5, 'mb_end')
    _log_ev(fb, b, cx, helpers, 'mbal', [('f', fb.get(1, 'kind')), ('raw%', raw), ('adj%', madj), ('st%', bal), ('n', fb.dyn(mn)),
                                         ('x', mcx), ('y', mcy)])
    fb.label('mb_end')
    fb.end_try(g6)

def _rt_directraze(rc):
    """Judge: our direct raze on the campaign base reads the coalition's balance there (raise only); logs `bkdr`."""
    (fb, zforce, b, cx, pw, bal, helpers, raw,) = _take(rc, 'fb zforce b cx pw bal helpers raw')
    # direct raze (rules/bkill.py: no order, so `bkbal` above never saw it): while our raze on the campaign base runs
    # (`bcdr` faction -> last acting pass, within BK_DR_LIVE s) a fight within BK_BAL_R of that base reads the
    # coalition's balance there: our armies + the plan partners' within BK_BAL_R of the base / the campaign's defense
    # reading D (`bcdsh`: the shared trimmed D, the forecast's their side at the base, guns included), raise only (match 69: Fremen's raze
    # armies at Arrakeen retreated 71 times at local raw 0.4-0.8 while the partners stood next to them). Logs `bkdr`
    g4 = fb.try_()
    fb.op('JTrue', cond=zforce, offset='dz_end')
    dzl = _bk_target(fb, b, cx, 1, 'dz_end')
    dzbe = bks.camp_base(fb, b, cx, 1, dzl, 'dz_end')  # the campaign base this faction is bound to
    dzt = fb.reg(cx.t('f64'))
    dzv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.RAZE_ACT), fb.dyn(1))
    fb.op('JNull', reg=dzv, offset='dz_end')
    fb.op('SafeCast', dst=dzt, src=dzv)
    fb.op('Sub', dst=dzt, a=b.field(_state(fb, b, cx), 'time'), b=dzt)
    fb.op('JSGt', a=dzt, b=b.const('f64', BK_DR_LIVE), offset='dz_end')
    dzc = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=dzc, offset='dz_end')
    dzx, dzy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Sub', dst=dzx, a=b.field(dzbe, 'posx'), b=b.field(dzc, 'x'))
    fb.op('Mul', dst=dzx, a=dzx, b=dzx)
    fb.op('Sub', dst=dzy, a=b.field(dzbe, 'posy'), b=b.field(dzc, 'y'))
    fb.op('Mul', dst=dzy, a=dzy, b=dzy)
    fb.op('Add', dst=dzx, a=dzx, b=dzy)
    fb.op('JSGt', a=dzx, b=b.const('f64', BK_BAL_R * BK_BAL_R), offset='dz_end')
    dzd = bks.shared_defense(fb, b, cx, 1, 'dz_end')  # the shared (trimmed) D
    fb.op('JSLte', a=dzd, b=b.const('f64', 0), offset='dz_end')
    dzm, dzq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dzm, src=b.const('f64', 0))
    dzar = b.field(_state(fb, b, cx), 'armies')
    fb.op('JNull', reg=dzar, offset='dz_end')
    dzk = fb.reg(cx.t('i32'))
    dza = _army_loop(fb, b, dzar, b.field(dzar, 'length'), dzk, 'dzl', 'dzld')
    fb.op('JNotNull', reg=b.field(dza, 'harvestComponent'), offset='dzl')
    dzo = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=dzo, src=b.call('ent.Entity.get_owner', dza))
    fb.op('JNull', reg=dzo, offset='dzl')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', dza, dzbe), b=b.const('f64', BK_BAL_R), offset='dzl')
    fb.op('JEq', a=dzo, b=1, offset='dz_add')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), 1, dzo), offset='dzl')
    _bk_partner(fb, b, cx, 1, dzo, 'dz_add')
    fb.op('JAlways', offset='dzl')
    fb.label('dz_add')
    fb.op('Call1', dst=dzq, fun=pw, arg0=dza)
    fb.op('Add', dst=dzm, a=dzm, b=dzq)
    fb.op('JAlways', offset='dzl')
    fb.label('dzld')
    # raise only (match 71: two-sided, it read Harkonnen's 13:1 and 108:1 fights at Arrakeen as 0.37, M 386k / D 1.02M,
    # and pulled the wave out; D counts every army that can reach the base and its guns, far more than one fight):
    # the coalition keeps early arrivals in, a fight winning locally stays won
    dzr = fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=dzr, a=dzm, b=dzd)
    fb.op('JSLte', a=dzr, b=bal, offset='dz_end')
    fb.op('Mov', dst=bal, src=dzr)
    _throttle(fb, b, cx, 'bkdr', 0, 5, 'dz_end')
    _log_ev(fb, b, cx, helpers, 'bkdr', [('f', fb.get(1, 'kind')), ('raw%', raw), ('ob%', bal), ('M', dzm),
                                         ('D', dzd)])
    fb.label('dz_end')
    fb.end_try(g4)

def _rt_wave(rc):
    """Judge: the wave hold and the rotation of wave armies out of the gun."""
    (fb, b, cx, helpers, bal, zforce,) = _take(rc, 'fb b cx helpers bal zforce')
    _wave_hold(fb, b, cx, helpers, bal, zforce)
    rotate_block(fb, b, cx, helpers, bal, zforce)

def _rt_wzb(rc):
    """Log: the `wzb` diagnostic, every fight's balance once per WZB_T s per warzone."""
    (fb, b, cx, helpers, raw, bal,) = _take(rc, 'fb b cx helpers raw bal')
    # diagnostic `wzb`: every fight's balance once per WZB_T s per warzone (raw = vanilla, adj = what vanilla
    # compares with RETREAT): explains fights that never retreat (a lone army dying to village militia)
    g2 = fb.try_()
    fb.op('JNull', reg=0, offset='wz_end')
    _throttle(fb, b, cx, 'wzb', 0, WZB_T, 'wz_end')
    c2 = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=c2, offset='wz_end')
    _log_ev(fb, b, cx, helpers, 'wzb', [('f', fb.get(1, 'kind')), ('raw%', raw), ('adj%', bal),
                                        ('x', fb.get(c2, 'x')), ('y', fb.get(c2, 'y'))])
    fb.label('wz_end')
    fb.end_try(g2)

def _rt_install(rc):
    """Return the balance, build the wrapper and put it in both getWarzonePowerBalance calls."""
    (fb, bal, new_ids, cx, orig,) = _take(rc, 'fb bal new_ids cx orig')
    fb.op('Ret', ret=bal)
    w = fb.build()
    new_ids.add(w)
    f = cx.fn('logic.ai.AIUnits.unitMicroManagement')
    sites = [op for op in f.ops if op.df.get('fun') is not None and op.df['fun'].value == orig.findex.value]
    if len(sites) != 2:
        raise ValueError(f'retreat: expected 2 getWarzonePowerBalance calls in unitMicroManagement, found {len(sites)}')
    for op in sites:
        gate_site(cx, op, w, new_ids, 1, ())  # rules/vgate.py
    _give(rc, report={'retreat-terrain': len(sites)})


def build_retreat(cx, terrain, new_ids, helpers, pw, short, mission, land):
    """Fight retreat (unitMicroManagement: retreat when HAI.getWarzonePowerBalance <= RetreatRatio): both calls go
    through a wrapper returning balance * aimod_terrain(faction, zone at the warzone centroid) * supply factor.
    Own land: hold to ~0.5 (we heal there); enemy land: leave below ~0.8; open field: RETREAT. Supply factor =
    1 - SUP_PEN * (power of our armies within FLEE_R of the centroid that are `short`) / (all of ours there): a
    starving army leaves a fight it isn't clearly winning, and vanilla's retreat then cancels its orders, sends
    Resupply and force-flees it (the only vanilla path that pulls armies out of a fight; a plain Resupply order
    stalls in Regroup while micro keeps attacking). Original value on any error.
    Vanilla returns exactly 1.0 when the warzone holds no enemy power (HPowerScore.compute), e.g. only a neutral
    unit or a structure left: that value passes unchanged (x terrain x supply made it 0.64 and a winning stack left
    an enemy village it could pillage), except disengage: one of our armies there has a Resupply order and none a
    Military one -> 0 (log act `disengage`); not while one of ours there is on a Defense order.
    Neutral fight: the neutral armies (owner null: Militia, Rebels, Renegades, raiders) fighting within FLEE_R of the
    centroid are the enemy vanilla doesn't count. Our power there <= RETREAT x theirs -> balance 0 whatever order the
    armies are on (mission, Defense, campaign: log act `neutral`, with `en` / `my`); a stronger side keeps the rules above.
    Life sample: every call records the life ratio of our armies near the centroid (map `alr`) for `odead`'s `lr`.
    Recall: when every one of our armies in the warzone is `short` and none is in a Military order (its hunt / siege
    ended, e.g. hunt abort `supply` -> Resupply), the balance is 0: vanilla force-flees them home. Otherwise micro keeps
    attacking whatever is in reach, and a winning stack pursues a fleeing enemy deep into its land (Atreides chased
    fleeing Smugglers ~170 past Huldad to Sin-Al'no for 40 s after the supply abort, all 5 armies starved to 0). A
    starving army that isn't on a mission has nothing to win.
    Stranded: a short army whose supply can't pay the walk to our land (< SUP_WALK x aimod_land) counts as not short
    (no supply penalty, no recall): fleeing would starve it on the way and get it shot in the back, so the plain
    terrain-adjusted balance decides and a fight it is winning is finished (log act `stranded` when that held it).
    Doomed: a stranded army whose dry stretch home (aimod_land - supply / SUP_WALK) >= DRY_DEATH_D x its health ratio
    would die walking (0 supply costs up to its whole health per day); when doomed armies hold DOOM_SHARE of our power
    in the fight, the balance is at least DOOM_HOLD: they fight it out (log act `doomed`; user: a far task whose drop
    ran out must not turn back into death). Trivial / pursuit still end a fight with nothing to win.
    Pursuit: the at-war power within CONTACT of the centroid lost less than PROGRESS in PURSUIT_T s (per warzone,
    measured all the time), none of our armies there is on a Military order and the fight is off our zone: balance
    0. Micro follows a fleeing army at our own speed forever.
    March stack: a fight with one of our go's marchers in it also counts our marchers and the plan partners' within
    MARCH_JOIN_R of the centroid (balance x (tot + they) / tot, raise only: log `mbal`); a stack that holds is announced to
    the go (maps `mfx` / `mfy` / `mft`, go.py).
    Trivial: off our zone, the at-war power within CONTACT < TRIVIAL x ours within FLEE_R, none of ours there on a
    Military order: balance 0 (log act `trivial`; overrides stranded: a stack held in enemy land for a dying army
    starves under their turrets, which the balance doesn't count).
    Emitted as one function by the stage emitters `_rt_*` above, in order (life, latch, zone, supply, pursuit, trivial,
    capside, approach, log; neutral, orders, defense, campaign, disengage; strike, bkbal, sinc, march, directraze, vlatch (heal/vlatch.py), homehold (heal/homehold.py), wave, wzb,
    install), which share the prologue's registers through `rc` (`_take` / `_give`, as rules/bkcamp)."""
    orig = cx.fn('$HAI.getWarzonePowerBalance')
    args = [a.value for a in cx.code.types[orig.type.value].definition.args]
    fb = FB(cx, args, cx.t('f64'), fun_type=orig.type.value)
    b = B(fb)
    bal, raw = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Call3', dst=bal, fun=orig.findex.value, arg0=0, arg1=1, arg2=2)
    fb.op('Mov', dst=raw, src=bal)
    sf = b.const('f64', 1)
    # a deliberate 0 (latch / forced retreat below): the raise-only passes after `end` (bkbal, bkdr) leave it alone
    # (review 2026-10-25: they raised a latched direct-raze fight back in the same tick)
    zforce = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=zforce, value=False)
    mbd = fb.reg(cx.t('bool'))  # a main-base Defense of ours near the fight: set by homehold._rt_mbd (before the judge), read by _rt_homehold
    fb.op('Bool', dst=mbd, value=False)
    # our power there (_rt_supply) / the retreat ratio: the raise-only passes after the guard (_rt_march) read them on
    # every path, the guard's trap path included (0 there: the pass skips)
    tot, r = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=tot, src=b.const('f64', 0))
    fb.op('Mov', dst=r, src=tot)
    guard = fb.try_()
    fb.op('Mov', dst=r, src=_ratio(fb, b, RETREAT))
    rc = SimpleNamespace(**locals())  # the context the stage emitters share (their locals), as in rules/bkcamp
    _rt_life(rc)
    _rt_latch(rc)
    _rt_mbd(rc)
    _rt_zone(rc)
    _rt_supply(rc)
    _rt_pursuit(rc)
    _rt_trivial(rc)
    _rt_capside(rc)
    _rt_approach(rc)
    _rt_log(rc)
    _rt_neutral(rc)
    _rt_orders(rc)
    _rt_defense(rc)
    _rt_campaign(rc)
    _rt_disengage(rc)
    _rt_strike(rc)
    _rt_bkbal(rc)
    _rt_sinc(rc)
    _rt_march(rc)
    _rt_directraze(rc)
    vanilla_latch(rc)  # before the home hold: a held vanilla latch must not undo a defender at its own base
    _rt_homehold(rc)
    _rt_wave(rc)
    _rt_wzb(rc)
    _rt_install(rc)
    return rc.report


