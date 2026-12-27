"""Release spare armies from an occupation under way (AI-POLICY §5a "Armies, positions, hazards").

Why: once our capture / pillage is in Action and the militia is beaten (occupation progress > 0), one army finishes it
(AIOrder.removeUnit cancels an order only before Action or when it empties), yet vanilla keeps every army of the
order standing there until it ends. User: "1 unit can always finish things"; free the rest whenever the place holds no
danger, and when a structure of ours needs them (raid.py `defend` / `home` split).

aimod_relunits(order, faction, keep) -> armies released. Who stays: an army below RELEASE_SUP supply (the pillage refill /
the captured village resupplies it there), on an Annex also one below RELEASE_LIFE health (it heals at the new
village), and always the keeper: the weakest permanent ground army occupying the target (Army.occupiedStructure ==
the order's target: only an army in occupation range holds the capture, and vanilla doesn't re-send an idle order
army into a village already under our siege; aimod_pw, hasSafeRegen: a temporary one disbands and the emptied order
is cancelled; the weakest occupying ground one if none is permanent; never a flyer: Unit.isFlying armies can't
occupy). No occupying ground army found: nothing is released. Everyone else is removed from the order
(idle: vanilla's Defense / our hunts / raid pick them up). Nothing is released from an order of one army or when all
need the refill. keep: power (aimod_pw) the staying armies must still hold; an army leaves only while the rest keep at
least that much (release and raid split: ENTER x the relevant enemy side at the target / terrain: Fremen's Liberate of Arknit,
95 from Arrakeen and winning 12:1, was split `home` at 22:24, 8 of 14 armies (96% of its power) left and the 6
weakest were wiped by Atreides' relief). The caller checks phase Action and progress > 0. Capture speed doesn't depend
on the army count (user).

aimod_release(mil, dt), tick chain every RELEASE_CHECK s: our Military Annex / Pillage / Liberate
orders on a structure in Action with progress > 0 and 2+ armies, uncontested and with no active militia:
computes local danger plus relief in the remaining siege window for enemy Annex / Liberate. Keep enough
nearby power to cover that danger, with one occupying keeper or three ground guards on enemy captures.
Logs `release` (tgt, sa, n released, of).
Rejoin (same pass, any army count): an occupation under way (progress > 0, or one started in this siege with no
militia alive and the siege still ours: a frozen capture may lose its progress) where no order army occupies the target
gets the nearest available ground army via doAction("ArmySiege", EEntity(target)) (vanilla Action's own
call; vanilla re-sends it only while the village isn't under our siege, so a capture whose occupier walked off
froze), at most once per order per REJOIN_T s; logs `rejoin` (tgt, a, d, pr, n). The keeper is protected from
vanilla picks (heal.py pick-life: the last army of an order in Action). Fails safe: in a trap."""
from rules.commands import _approaching_attack, _do_on, _if_rejected, _take_army
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.micro import skip_focus, skip_withdrawing
from rules.occhold import include_relief

RELEASE_CHECK = 5   # s: scan period
REJOIN_T = 10       # s: at most one rejoin per order this often (the walk in takes a few seconds)
MCLR_T = 8          # s: militia clear: an army gets ArmyFight on another faction's militia at most this often
LIB_GUARD_MIN = 3   # enemy-owned Liberate/Annex (and Pillage with keep > 0): keep >= 3 healthy ground occupiers (matches OCCHOLD_LIB_GUARD)
RELEASE_KINDS = ('Annex', 'Pillage', 'Liberate')  # not sietch / renegade-base strikes: the sietch deploys its
# harass units mid-strike (SITE_REQ), a thinned force loses to them


def build_relunits(cx, pw):
    fb = FB(cx, [cx.t('logic.ai.AIOrder'), cx.t('ent.Faction'), cx.t('f64')], cx.t('i32'))
    b = B(fb)
    n = b.const('i32', 0)
    tp = fb.reg(cx.t('f64'))  # power of the armies still in the order
    zero, one = b.const('f64', 0), b.const('i32', 1)
    i0, two_i, four_i = b.const('i32', 0), b.const('i32', 2), b.const('i32', 4)
    big_i = b.const('i32', 0x7fffffff)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    units = b.field(0, 'units')
    fb.op('JNull', reg=units, offset='end')
    un = b.field(units, 'length')
    fb.op('JSLte', a=un, b=one, offset='end')
    occ_s = b.as_a(b.call('logic.ai.AIOrder.getTarget', 0), 'ent.Structure', 'end')
    occ_e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=occ_e, src=occ_s)
    tgt_own = b.call('ent.Entity.get_owner', occ_e)
    # Both routine release and raid's emergency split must be looking at our actual capture.
    osa = b.cast(fb.get(0, 'siegeAction'), 'String')
    fb.op('JNull', reg=osa, offset='end')
    siege = b.field(occ_s, 'siege')
    _occupation_matches(fb, b, 1, siege, osa, 'end')
    fb.op('JTrue', cond=b.field(siege, 'contested'), offset='end')
    fb.op('JTrue', cond=b.call('ent.comp.SiegeComponent.hasActiveMilitia', siege), offset='end')
    annex = b.call('String.__compare', osa, fb.dyn(fb.string('Annex')))
    sa_la, en_la = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=sa_la, value=False)
    fb.op('Bool', dst=en_la, value=False)
    fb.op('JNull', reg=tgt_own, offset='sla_d')
    fb.op('JEq', a=b.call('String.__compare', osa, fb.dyn(fb.string('Liberate'))), b=i0, offset='sla_y')
    fb.op('JEq', a=annex, b=i0, offset='sla_y')
    fb.op('JNotEq', a=b.call('String.__compare', osa, fb.dyn(fb.string('Pillage'))), b=i0, offset='sla_d')
    fb.op('JSLte', a=2, b=zero, offset='sla_d')  # enemy Pillage with local danger (keep > 0): protect top-3 ground occupiers
    fb.label('sla_y')
    fb.op('Bool', dst=sa_la, value=True)
    fb.label('sla_d')
    j = fb.reg(cx.t('i32'))
    p, best, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    needy = fb.reg(cx.t('bool'))
    weak, weakr = fb.reg(cx.t('ent.Army')), fb.reg(cx.t('ent.Army'))
    fb.op('Null', dst=weak)
    fb.op('Null', dst=weakr)
    bestr = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=bestr, src=b.const('f64', 1 << 30))
    fb.op('Bool', dst=needy, value=False)
    fb.op('Mov', dst=best, src=b.const('f64', 1 << 30))
    rsup, rlife = _ratio(fb, b, RELEASE_SUP), _ratio(fb, b, RELEASE_LIFE)
    hlife = _ratio(fb, b, PICK_LIFE)
    fb.op('Mov', dst=tp, src=zero)
    # Top-3 ground guard slots for enemy-owned Liberate/Annex or contested-neighborhood Pillage (keep > 0)
    g1, g2, g3 = (fb.reg(cx.t('ent.Army')) for _ in range(3))
    t1, t2, t3 = (fb.reg(cx.t('i32')) for _ in range(3))
    p1, p2, p3 = (fb.reg(cx.t('f64')) for _ in range(3))
    u1, u2, u3 = (fb.reg(cx.t('i32')) for _ in range(3))
    for gr, tr, pr_, ur in ((g1, t1, p1, u1), (g2, t2, p2, u2), (g3, t3, p3, u3)):
        fb.op('Null', dst=gr)
        fb.op('Mov', dst=tr, src=i0)
        fb.op('Mov', dst=pr_, src=zero)
        fb.op('Mov', dst=ur, src=big_i)
    gtier, gu = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    in_ring = fb.reg(cx.t('bool'))

    def slot_cmp(tier_, p_, u_, ts_, ps_, us_, lose, win):
        fb.op('JSLt', a=tier_, b=ts_, offset=lose)
        fb.op('JSGt', a=tier_, b=ts_, offset=win)
        fb.op('JSLt', a=p_, b=ps_, offset=lose)
        fb.op('JSGt', a=p_, b=ps_, offset=win)
        fb.op('JSGte', a=u_, b=us_, offset=lose)
        fb.op('JAlways', offset=win)

    def needs(a, yes, no):
        """jump to `yes` when army a needs the occupation's refill, else to `no`."""
        ms = b.call('ent.Army.get_maxSupply', a)
        nl = _uid('nl')
        fb.op('JSLte', a=ms, b=zero, offset=nl)
        fb.op('SDiv', dst=q, a=b.call('ent.Army.get_supply', a), b=ms)
        fb.op('JSLt', a=q, b=rsup, offset=yes)
        fb.label(nl)
        fb.op('JNotEq', a=annex, b=i0, offset=no)
        fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=rlife, offset=yes)
        fb.op('JAlways', offset=no)

    # A distant straggler cannot replace a defender at the village. Use the same radius in both passes.
    near = b.const('f64', ENGAGE_R)
    now = b.field(_state(fb, b, cx), 'time')
    a = _army_loop(fb, b, units, un, j, 'p1', 'p1d')
    skip_withdrawing(fb, b, cx, a, now, 'p1')
    needs(a, 'p1n', 'p1w')
    fb.label('p1n')
    fb.op('Bool', dst=needy, value=True)
    fb.label('p1w')
    fb.op('Call1', dst=p, fun=pw, arg0=a)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', a, occ_e), b=near, offset='p1_rank')
    fb.op('Add', dst=tp, a=tp, b=p)
    fb.label('p1_rank')
    # the keeper must walk: flying armies (ships) can't occupy, a ship left alone stalls the occupation (Harkonnen's
    # Pillage of Tab-Al'lon kept its H_Ship, released the H_Elite at 23%: stuck 8+ min)
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', a), offset='p1')
    fb.op('JTrue', cond=b.call('ent.Unit.isDeployed', a), offset='p1')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=_ratio(fb, b, LIFE_CRIT), offset='p1')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', a), b=zero, offset='p1_sup')
    fb.op('JSLte', a=b.call('ent.Army.get_supply', a), b=zero, offset='p1')
    fb.label('p1_sup')
    fb.op('Bool', dst=in_ring, value=False)
    fb.op('JNotEq', a=b.field(a, 'occupiedStructure'), b=occ_s, offset='p1_guard')
    fb.op('Mov', dst=in_ring, src=b.call('ent.comp.SiegeComponent.isInOccupationRange', siege, a))
    fb.label('p1_guard')
    # Enemy-owned Liberate/Annex: rank top-3 ground occupiers (matching occhold.py OCCHOLD_LIB_GUARD = 3)
    fb.op('JFalse', cond=sa_la, offset='p1_occ')
    fb.op('JEq', a=b.call('ent.Entity.get_owner', a), b=tgt_own, offset='p1_occ')
    fb.op('Bool', dst=en_la, value=True)
    fb.op('Mov', dst=gtier, src=one)
    fb.op('JFalse', cond=in_ring, offset='p1g_o')
    fb.op('Add', dst=gtier, a=gtier, b=four_i)
    fb.label('p1g_o')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=hlife, offset='p1g_h')
    fb.op('Add', dst=gtier, a=gtier, b=two_i)
    fb.label('p1g_h')
    fb.op('JFalse', cond=b.call('ent.Unit.hasSafeRegen', a), offset='p1g_r')
    fb.op('Add', dst=gtier, a=gtier, b=one)
    fb.label('p1g_r')
    fb.op('Mov', dst=gu, src=b.field(a, '__uid'))
    slot_cmp(gtier, p, gu, t1, p1, u1, 'p1g_2', 'p1g_s1')
    fb.label('p1g_s1')
    for dst_, src_ in ((g3, g2), (t3, t2), (p3, p2), (u3, u2), (g2, g1), (t2, t1), (p2, p1), (u2, u1)):
        fb.op('Mov', dst=dst_, src=src_)
    fb.op('Mov', dst=g1, src=a)
    fb.op('Mov', dst=t1, src=gtier)
    fb.op('Mov', dst=p1, src=p)
    fb.op('Mov', dst=u1, src=gu)
    fb.op('JAlways', offset='p1_occ')
    fb.label('p1g_2')
    slot_cmp(gtier, p, gu, t2, p2, u2, 'p1g_3', 'p1g_s2')
    fb.label('p1g_s2')
    for dst_, src_ in ((g3, g2), (t3, t2), (p3, p2), (u3, u2)):
        fb.op('Mov', dst=dst_, src=src_)
    fb.op('Mov', dst=g2, src=a)
    fb.op('Mov', dst=t2, src=gtier)
    fb.op('Mov', dst=p2, src=p)
    fb.op('Mov', dst=u2, src=gu)
    fb.op('JAlways', offset='p1_occ')
    fb.label('p1g_3')
    slot_cmp(gtier, p, gu, t3, p3, u3, 'p1_occ', 'p1g_s3')
    fb.label('p1g_s3')
    fb.op('Mov', dst=g3, src=a)
    fb.op('Mov', dst=t3, src=gtier)
    fb.op('Mov', dst=p3, src=p)
    fb.op('Mov', dst=u3, src=gu)
    fb.label('p1_occ')
    # ... and it must be the one occupying: only an army in occupation range holds the capture, vanilla re-sends
    # ArmySiege to idle order armies only while the village isn't under our siege (Smugglers' Annex of Aynno kept an
    # S_Sneak standing 53 out and released the occupying S_Trooper at 1%: nobody occupied, the capture froze)
    fb.op('JFalse', cond=in_ring, offset='p1')
    fb.op('JSGte', a=p, b=best, offset='p1r')
    fb.op('Mov', dst=best, src=p)
    fb.op('Mov', dst=weak, src=a)
    fb.label('p1r')
    # the keeper should be permanent: a temporary unit (no safe regen: Discovery_* recruits) disbands, and an emptied
    # order is cancelled with the capture
    fb.op('JFalse', cond=b.call('ent.Unit.hasSafeRegen', a), offset='p1')
    fb.op('JSGte', a=p, b=bestr, offset='p1')
    fb.op('Mov', dst=bestr, src=p)
    fb.op('Mov', dst=weakr, src=a)
    fb.op('JAlways', offset='p1')
    fb.label('p1d')
    fb.op('JNull', reg=weakr, offset='p1k')
    fb.op('Mov', dst=weak, src=weakr)
    fb.label('p1k')
    fb.op('JNull', reg=weak, offset='end')  # no ground army occupying it: nobody could finish it alone, release none
    fb.op('JSLt', a=tp, b=2, offset='end')  # reinforcement still required, including any rear units
    min_keep = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=min_keep, src=one)
    fb.op('JFalse', cond=en_la, offset='mk_ok')
    fb.op('Mov', dst=min_keep, src=b.const('i32', LIB_GUARD_MIN))
    fb.label('mk_ok')
    fb.op('JSLte', a=un, b=min_keep, offset='end')
    # pass 2, backwards (removeUnit shrinks the list): keepers (1 neutral/safe Pillage, 3 guarded enemy) and needy stay
    fb.op('Mov', dst=j, src=b.field(units, 'length'))
    b.loop_head('p2')
    fb.op('JSLte', a=j, b=i0, offset='end')
    fb.op('Sub', dst=j, a=j, b=one)
    x = b.as_a(b.call('hl.types.ArrayObj.getDyn', units, j), 'ent.Army', 'p2')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', x), offset='p2')
    fb.op('JTrue', cond=b.call('ent.Entity.isTransported', x), offset='p2')
    skip_withdrawing(fb, b, cx, x, now, 'p2')
    fb.op('JTrue', cond=en_la, offset='p2_en')
    fb.op('JEq', a=x, b=weak, offset='p2')  # neutral/safe Pillage: the keeper always stays (permanent if any)
    fb.op('JAlways', offset='p2_k')
    fb.label('p2_en')
    fb.op('JEq', a=x, b=g1, offset='p2')    # enemy-owned Liberate/Annex or guarded Pillage: top-3 healthy ground occupiers stay
    fb.op('JEq', a=x, b=g2, offset='p2')
    fb.op('JEq', a=x, b=g3, offset='p2')
    fb.label('p2_k')
    fb.op('JFalse', cond=needy, offset='p2go')
    needs(x, 'p2', 'p2go')
    fb.label('p2go')
    fb.op('JSLte', a=b.field(units, 'length'), b=min_keep, offset='end')  # never below min_keep
    px = fb.reg(cx.t('f64'))
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', x, occ_e), b=near, offset='p2_free')
    fb.op('Call1', dst=px, fun=pw, arg0=x)
    fb.op('Sub', dst=q, a=tp, b=px)
    fb.op('JSLt', a=q, b=2, offset='p2')  # the rest would fall below `keep`: it stays
    fb.op('Mov', dst=tp, src=q)
    fb.label('p2_free')
    _take_army(fb, b, cx, 0, x)
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset='p2')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=n)
    return fb.build()


def build_release(cx, helpers, relunits, threat, neutral, cover):
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    _tick(fb, b, cx, t, RELEASE_CHECK, 'end')
    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='end')
    zero, local = b.const('f64', 0), b.const('f64', LOCAL)
    k, ix, rn, un = (fb.reg(cx.t('i32')) for _ in range(4))
    d, q, pr, kp = (fb.reg(cx.t('f64')) for _ in range(4))
    ve = fb.reg(cx.t('ent.Entity'))
    no_ent = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=no_ent)
    t_false = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=t_false, value=False)
    no_arr = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=no_arr)
    kinds = [fb.dyn(fb.string(kd)) for kd in RELEASE_KINDS]
    unf0 = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=k, src=b.field(orders, 'length'))
    b.loop_head('o')
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset='end')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, k), 'logic.ai.AIOrder', 'o')
    fb.op('EnumIndex', dst=ix, value=b.field(o, 'type'))
    fb.op('JNotEq', a=ix, b=b.const('i32', MILITARY), offset='o')
    fb.op('JNotEq', a=b.field(o, 'phase'), b=b.const('i32', ACTION), offset='o')
    tt = b.field(o, 'targetType')
    fb.op('JNull', reg=tt, offset='o')
    fb.op('EnumIndex', dst=ix, value=tt)
    fb.op('JNotEq', a=ix, b=b.const('i32', T_STRUCT), offset='o')
    units = b.field(o, 'units')
    fb.op('JNull', reg=units, offset='o')
    fb.op('Mov', dst=un, src=b.field(units, 'length'))
    fb.op('JSLte', a=un, b=b.const('i32', 0), offset='o')
    fb.op('ToSFloat', dst=unf0, src=un)
    sa = b.cast(fb.get(o, 'siegeAction'), 'String')
    fb.op('JNull', reg=sa, offset='o')
    for kdyn in kinds:
        nxt = _uid('kd')
        fb.op('JNotEq', a=b.call('String.__compare', sa, kdyn), b=b.const('i32', 0), offset=nxt)
        fb.op('JAlways', offset='kok')
        fb.label(nxt)
    fb.op('JAlways', offset='o')
    fb.label('kok')
    s = b.as_a(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Structure', 'o')
    fb.op('Mov', dst=ve, src=s)
    sg = b.field(s, 'siege')
    fb.op('JNull', reg=sg, offset='o')
    # militia clear: the village's militia was raised by another faction's siege (spawnMilitia targets
    # besiegers[0]'s owner): vanilla micro gives us no role against it (the village isn't besieged by us) and Action
    # re-sends ArmySiege to our idle armies, which can't start while that militia stands (Fremen at O-Al'nit after
    # Smugglers' Annex, match 2026-10-04 18:5x: progress 0 for 3 min, armies clicking the village). Our idle order
    # armies attack the nearest militia army (user: the neutrals-fighting-our-enemy exemption doesn't hold once we
    # want the village ourselves)
    def skip_busy(army, skip):
        _skip_striking(fb, b, cx, helpers, army, skip)
        skip_withdrawing(fb, b, cx, army, t, skip)
        skip_focus(fb, b, cx, army, t, skip)

    fb.op('JFalse', cond=b.call('ent.comp.SiegeComponent.hasActiveMilitia', sg), offset='mc_no')
    fb.op('JEq', a=b.field(sg, 'besiegingFaction'), b=fac, offset='mc_no')
    mil = b.cast(fb.get(sg, 'activeMilitia', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=mil, offset='o')
    mn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=mn, src=b.field(mil, 'length'))
    mci, mcj = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    mbd, mq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    mbest = fb.reg(cx.t('ent.Entity'))
    ma = _army_loop(fb, b, units, un, mci, 'mcl', 'o')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ma), offset='mcl')
    fb.op('JNotNull', reg=b.field(ma, 'harvestComponent'), offset='mcl')
    skip_busy(ma, 'mcl')
    fb.op('Null', dst=mbest)
    fb.op('Mov', dst=mbd, src=b.const('f64', 1 << 30))
    fb.op('Int', dst=mcj, ptr=cx.code.add_i32(0).value)
    b.loop_head('mcm')
    fb.op('JSGte', a=mcj, b=mn, offset='mcmd')
    mm = b.cast(b.call('hl.types.ArrayObj.getDyn', mil, mcj), 'ent.Army')
    fb.op('Incr', dst=mcj)
    fb.op('JNull', reg=mm, offset='mcm')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', mm), offset='mcm')
    fb.op('Mov', dst=mq, src=b.call('ent.Entity.getDistTo', ma, mm))
    fb.op('JSGte', a=mq, b=mbd, offset='mcm')
    # Rank reachable enemies for this attacker. A nearer ineligible target must not mask a valid one.
    verdict = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=verdict, fun=helpers['leave'], arg0=ma, arg1=mm, arg2=no_ent)
    fb.op('JSLt', a=verdict, b=b.const('i32', 0), offset='mcm')
    fb.op('Mov', dst=mbd, src=mq)
    fb.op('Mov', dst=mbest, src=mm)
    fb.op('JAlways', offset='mcm')
    fb.label('mcmd')
    fb.op('JNull', reg=mbest, offset='mcl')
    _approaching_attack(fb, b, cx, ma, fb.string('ArmyFight'), mbest, 'mcl')
    _throttle(fb, b, cx, 'mclr', ma, MCLR_T, 'mcl')
    mae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=mae, src=ma)
    mok = _do_on(fb, b, cx, mae, 'ArmyFight', mbest, fac)
    _log_ev(fb, b, cx, helpers, 'mclr', [('f', fb.get(fac, 'kind')), ('tgt', ve), ('a', mae), ('m', mbest),
                                         ('d', mbd), ('ok', mok)])
    fb.op('JAlways', offset='mcl')
    fb.label('mc_no')
    fb.op('Mov', dst=pr, src=b.call('ent.comp.SiegeComponent.getOccupationActionProgress', sg))
    # rejoin also when the progress went back to 0 without an occupier: an occupation started in this siege
    # (occupationStartTime > 0), no militia alive and the siege is still ours
    fb.op('JSGt', a=pr, b=zero, offset='rj_go')
    fb.op('JSLte', a=b.field(sg, 'occupationStartTime'), b=zero, offset='o')  # militia fight still on
    fb.op('JTrue', cond=b.call('ent.comp.SiegeComponent.hasActiveMilitia', sg), offset='o')
    fb.op('JNotEq', a=b.field(sg, 'besiegingFaction'), b=fac, offset='o')
    fb.label('rj_go')
    # A rival's progress cannot authorize a rejoin. A vacated siege can still belong to our faction.
    occupier = b.call('ent.comp.SiegeComponent.getOccupierFaction', sg)
    fb.op('JEq', a=occupier, b=fac, offset='rj_ours')
    fb.op('JNotNull', reg=occupier, offset='o')
    fb.op('JNotEq', a=b.field(sg, 'besiegingFaction'), b=fac, offset='o')
    fb.label('rj_ours')
    # rejoin: nobody of the order occupies the target -> the nearest free ground army gets vanilla's
    # ArmySiege again (vanilla re-sends it only while the village isn't under our siege, so a capture whose occupier
    # left freezes for good: Aynno 1% with an idle S_Sneak 53 out; Atreides' Gurlon with an A_Elite 35 out)
    rj, rjd, rjq = fb.reg(cx.t('ent.Army')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    refused = _global_map(fb, b, cx, 'rjref')
    sent = _global_map(fb, b, cx, 'rejoin')
    b.loop_head('rj_pick')
    fb.op('Null', dst=rj)
    fb.op('Mov', dst=rjd, src=b.const('f64', 1 << 30))
    rji = fb.reg(cx.t('i32'))
    ra = _army_loop(fb, b, units, un, rji, 'rjl', 'rjd')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', ra), offset='rjl')  # flyers cannot occupy: never suppress rejoin
    fb.op('JTrue', cond=b.call('ent.Unit.isDeployed', ra), offset='rjl')
    fb.op('JNotEq', a=b.field(ra, 'occupiedStructure'), b=s, offset='rj_free')
    fb.op('JTrue', cond=b.call('ent.comp.SiegeComponent.isInOccupationRange', sg, ra), offset='rj_ok')
    fb.label('rj_free')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ra), offset='rjl')  # only this fighter is busy
    fb.op('JNotNull', reg=b.field(ra, 'harvestComponent'), offset='rjl')
    skip_busy(ra, 'rjl')
    age = _age(fb, b, cx, refused, ra, t, 'rj_ready')
    fb.op('JSLt', a=age, b=b.const('f64', REJOIN_T), offset='rjl')
    fb.label('rj_ready')
    fb.op('Mov', dst=rjq, src=b.call('ent.Entity.getDistTo', ra, ve))
    fb.op('JSGte', a=rjq, b=rjd, offset='rjl')
    fb.op('Mov', dst=rjd, src=rjq)
    fb.op('Mov', dst=rj, src=ra)
    fb.op('JAlways', offset='rjl')
    fb.label('rjd')
    fb.op('JNull', reg=rj, offset='o')  # nobody can occupy (flyers only): leave it to vanilla
    _approaching_attack(fb, b, cx, rj, fb.string('ArmySiege'), ve, 'o')
    last = _age(fb, b, cx, sent, o, t, 'rj_send')
    fb.op('JSLt', a=last, b=b.const('f64', REJOIN_T), offset='o')
    fb.label('rj_send')
    rje = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=rje, src=rj)
    result = _do_on(fb, b, cx, rje, 'ArmySiege', ve, fac)
    _if_rejected(fb, b, cx, result, 'rj_failed')
    b.call('haxe.ds.ObjectMap.set', sent, fb.dyn(o), fb.dyn(t))
    _log_ev(fb, b, cx, helpers, 'rejoin', [('f', fb.get(fac, 'kind')), ('tgt', ve), ('a', rje), ('d', rjd), ('pr%', pr),
                                           ('n', unf0)])
    fb.op('JAlways', offset='o')
    fb.label('rj_failed')
    # One refusal cannot consume the whole order's cooldown. Exclude this army before picking again.
    b.call('haxe.ds.ObjectMap.set', refused, fb.dyn(rj), fb.dyn(t))
    fb.op('JAlways', offset='rj_pick')
    fb.label('rj_ok')
    fb.op('JSLte', a=pr, b=zero, offset='o')  # release: only once the occupation runs
    fb.op('JSLt', a=un, b=b.const('i32', 2), offset='o')
    fb.op('JTrue', cond=b.field(sg, 'contested'), offset='o')  # contested: never release while a blocker pauses progress
    fb.op('JTrue', cond=b.call('ent.comp.SiegeComponent.hasActiveMilitia', sg), offset='o')
    # At Esh-Al'khelon 15 of 18 left while visible relief stood 278-305 away. The rest retreated 50 s later.
    fb.op('Call3', dst=d, fun=threat, arg0=fac, arg1=ve, arg2=local)
    owner = b.call('ent.Entity.get_owner', ve)
    fb.op('JNull', reg=owner, offset='local_only')
    fb.op('JEq', a=owner, b=fac, offset='local_only')
    fb.op('JEq', a=b.call('String.__compare', sa, fb.dyn(fb.string('Pillage'))), b=b.const('i32', 0), offset='local_only')
    include_relief(fb, b, cx, helpers, fac, s, ve, owner, d)
    fb.label('local_only')
    fb.op('Call3', dst=q, fun=neutral, arg0=fac, arg1=ve, arg2=local)
    fb.op('Add', dst=d, a=d, b=q)
    fb.op('CallN', dst=q, fun=cover, args=[fac, ve, no_ent, t_false, no_arr])
    fb.op('Add', dst=d, a=d, b=q)
    fb.op('Mov', dst=kp, src=zero)
    fb.op('JSLte', a=d, b=zero, offset='rel_go')
    tf = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=tf, src=b.const('f64', 1.0))
    if 'terrain' in helpers:
        fb.op('Call2', dst=tf, fun=helpers['terrain'], arg0=fac, arg1=b.call('ent.Entity.get_zone', ve))
        fb.op('JSGt', a=tf, b=zero, offset='rtf_ok')
        fb.op('Mov', dst=tf, src=b.const('f64', 1.0))
        fb.label('rtf_ok')
    fb.op('Mul', dst=kp, a=d, b=_ratio(fb, b, ENTER))
    fb.op('SDiv', dst=kp, a=kp, b=tf)
    fb.label('rel_go')
    fb.op('Call3', dst=rn, fun=relunits, arg0=o, arg1=fac, arg2=kp)
    fb.op('JSLte', a=rn, b=b.const('i32', 0), offset='o')
    rnf, unf = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=rnf, src=rn)
    fb.op('ToSFloat', dst=unf, src=un)
    _log_ev(fb, b, cx, helpers, 'release', [('f', fb.get(fac, 'kind')), ('tgt', ve), ('sa', sa), ('n', rnf),
                                            ('of', unf), ('pr%', pr)])
    fb.op('JAlways', offset='o')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
