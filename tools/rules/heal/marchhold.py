"""The march stack's fight judge (split out of heal/retreat.py, size limit; code moved verbatim): a fight with one of our go's marchers in it counts the whole march stack."""
from rules.common import *  # noqa: F401,F403
from rules.armyclaims import _bk_partner
from rules import bkstate as bks
from rules.bkcamp.shared import _take
from rules.heal.marchtrade import _march_trade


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
    # the trade's sums (below): the whole march stack's power and army count (any distance), the visible at-war power within MARCH_JOIN_R
    mall, men, mnf, mone, min_ = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=min_, src=zero)  # the power of the march members within MARCH_JOIN_R of the fight (fighting armies included): the force in the fight
    fb.op('Mov', dst=mall, src=zero)
    fb.op('Mov', dst=men, src=zero)
    fb.op('Mov', dst=mnf, src=zero)
    fb.op('Mov', dst=mone, src=b.const('f64', 1))
    mk = fb.reg(cx.t('i32'))
    mo = fb.reg(cx.t('ent.Faction'))
    ma = _army_loop(fb, b, mar, b.field(mar, 'length'), mk, 'mbl', 'mbd')
    fb.op('JNotNull', reg=b.field(ma, 'harvestComponent'), offset='mbl')
    fb.op('Mov', dst=mo, src=b.call('ent.Entity.get_owner', ma))
    fb.op('JNull', reg=mo, offset='mbl')
    fb.op('JEq', a=mo, b=1, offset='mb_own')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), 1, mo), offset='mb_foe')
    _bk_partner(fb, b, cx, 1, mo, 'mb_own')
    fb.op('JAlways', offset='mbl')
    fb.label('mb_foe')  # an enemy army we can see within MARCH_JOIN_R of the fight: the other side of the trade (`en` of `_rt_pursuit`, wider)
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', ma, 1), offset='mbl')
    _dist2(fb, b, ma, mcx, mcy, mdx, mdy)
    fb.op('JSGt', a=mdx, b=b.const('f64', MARCH_JOIN_R * MARCH_JOIN_R), offset='mbl')
    fb.op('Call1', dst=mp, fun=pw, arg0=ma)
    fb.op('Add', dst=men, a=men, b=mp)
    fb.op('JAlways', offset='mbl')
    fb.label('mb_own')
    bks.march_member(fb, b, cx, ma, 'mb_m', 'mbl')
    fb.label('mb_m')
    fb.op('Call1', dst=mp, fun=pw, arg0=ma)
    fb.op('Add', dst=mall, a=mall, b=mp)
    fb.op('Add', dst=mnf, a=mnf, b=mone)
    _dist2(fb, b, ma, mcx, mcy, mdx, mdy)
    fb.op('JSGt', a=mdx, b=b.const('f64', MARCH_JOIN_R * MARCH_JOIN_R), offset='mbl')
    fb.op('Add', dst=min_, a=min_, b=mp)
    fb.op('JSGt', a=mdx, b=b.const('f64', FLEE_R * FLEE_R), offset='mb_far')
    fb.op('JNotEq', a=mo, b=1, offset='mbl')  # inside the warzone: vanilla's balance has it; ours marks the fight as the march's
    fb.op('Bool', dst=mhere, value=True)
    fb.op('JAlways', offset='mbl')
    fb.label('mb_far')
    fb.op('Add', dst=mext, a=mext, b=mp)
    fb.op('Incr', dst=mn)
    fb.op('JAlways', offset='mbl')
    fb.label('mbd')
    fb.op('JFalse', cond=mhere, offset='mb_end')
    # a marcher of ours is in this fight: stamp its point (`mex` / `mey` / `met`, whatever the balance is). The march loops (shared.py
    # `_march_join`) send that marcher into the fight point, never on along its route: killplan 071904 g1395, the 4 of 12 armies inside
    # FLEE_R of Atreides' 531k fell through to a Move to the ring (650, 886) while the 8 behind were called into the fight, so the stack
    # split in two at the first contact and the front four fled one by one (`loss flee` x9)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'mex'), fb.dyn(1), fb.dyn(mcx))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'mey'), fb.dyn(1), fb.dyn(mcy))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'met'), fb.dyn(1), fb.dyn(b.field(_state(fb, b, cx), 'time')))
    _march_trade(rc, mall, men, mnf, min_)
    fb.op('JSGt', a=bal, b=r, offset='mb_end')  # the fight stands as it is: nobody needs calling in
    # the stack holds this fight as one body (`_wave_hold`'s rule for the committed wave: the balance is no judge of the go, the exits are
    # the armies' own life / supply floors, the rotation and the go's end): killplan 071904, the retreat latch (the balance hovering at
    # 0.59-0.74 around RETREAT) was carried out by the idle armies only: at g1402 nine armies were in the fight and one fled, the eight
    # under our Move orders stayed; at g1419 four fled, so each leaver cut the stack that stayed by ((n - 1) / n) ^ MARCH_LAW. All of it is
    # called in and held at RETREAT + 0.01 whatever the stack reads, or none is: a one-sided retreat is the worst of the three
    mhold = fb.reg(cx.t('f64'))
    fb.op('Add', dst=mhold, a=r, b=_ratio(fb, b, 0.01))
    fb.op('JSGt', a=mext, b=zero, offset='mb_ext')
    fb.op('Mov', dst=bal, src=mhold)
    fb.op('JAlways', offset='mb_end')
    fb.label('mb_ext')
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
    mst = fb.reg(cx.t('f64'))  # what the stack reads (logged), whether or not it holds the fight
    fb.op('Mov', dst=mst, src=bal)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'mfx'), fb.dyn(1), fb.dyn(mcx))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'mfy'), fb.dyn(1), fb.dyn(mcy))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'mft'), fb.dyn(1), fb.dyn(b.field(_state(fb, b, cx), 'time')))
    fb.op('JSGt', a=bal, b=r, offset='mb_log')
    fb.op('Mov', dst=bal, src=mhold)
    fb.label('mb_log')
    _throttle(fb, b, cx, 'mbal', 0, 5, 'mb_end')
    _log_ev(fb, b, cx, helpers, 'mbal', [('f', fb.get(1, 'kind')), ('raw%', raw), ('adj%', madj), ('st%', mst), ('n', fb.dyn(mn)),
                                         ('x', mcx), ('y', mcy)])
    fb.label('mb_end')
    fb.end_try(g6)
