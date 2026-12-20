"""March stack trade: the measured trade of a fight with one of our go's marchers in it (retreat.py `_rt_march`; read by bkcamp/phase.py `kfbad`)."""
from rules.common import *  # noqa: F401,F403
from rules.common import _take
from rules.armyclaims import _bk_target
from rules import bkstate as bks

MARCH_TRADE_STRIKE_LOSS = 0.42  # committed base-kill strike (`bks.STRIKE[be]` active): require >= 42% peak loss (vs 25% en-route) before `mtrd`
MARCH_TRADE_STRIKE_E = 0.75     # committed base-kill strike: require fighting stack Sin < 0.75 * E (vs 1.0 * E en-route) before `mtrd`


def _march_trade(rc, mall, men, mnf, min_):
    """The march stack's trade in the fight at this warzone; jumps to `mb_end` (no raise, no hold, no call-in) while it reads bad."""
    (fb, b, cx, helpers, bal, zforce,) = _take(rc, 'fb b cx helpers bal zforce')
    # Built (64) held a go marcher's fight at RETREAT + 0.01 whatever it read ("Risk: no floor"); killplan 082449: Fremen's stack 15 -> 5 armies
    # (g1385-1435) for the base's 40000 -> 38428, Harkonnen's 417k -> 302k at g1892-1925 against visible Atreides power that stayed 405-431k,
    # `mbal` st 50-470 x. `st` is not a trade: it scales the local balance by (stack / the armies in the zone) ^ MARCH_LAW, but the enemy
    # side stays the warzone's own, so a stack with 1-3 armies at the contact reads 100 x whatever the enemy has around it.
    # The trade is measured instead, per warzone: S = the power of every march member (any distance, the stack as a whole), E = the visible
    # at-war power within MARCH_JOIN_R of the fight, B = the campaign base's life ratio; each against its value when the fight was first read
    # (peak S / peak E; a warzone not read for MARCH_TRADE_GAP s starts anew). Bad: the stack lost MARCH_TRADE_LOSS of its peak and that
    # is more than the enemy lost (share of its peak) and more than the base's damage earns (MARCH_TRADE_BASE armies per 1% of life, the kit
    # strike's bar, as a share of the stack's armies). A good trade keeps the hold and the call-in: a stack that takes the base down, or
    # wears the defenders down faster than itself, plows on. A bad one gets nothing from this pass and stamps `mbbad` (faction -> time):
    # the go reads it (bkcamp/phase.py `kfbad`) and ends in regroup, which releases every marcher together. Logs `mtrd`.
    zero = b.const('f64', 0)
    t, mour, po, pe, h0, hnow, q = (fb.reg(cx.t('f64')) for _ in range(7))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    fb.op('Mov', dst=mour, src=mall)
    fb.op('JSLte', a=mour, b=zero, offset='mt_ok')
    mt_sk = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=mt_sk, value=False)
    fb.op('Mov', dst=hnow, src=zero)
    mld = _bk_target(fb, b, cx, 1, 'mt_nb')
    mbe_ = bks.camp_base(fb, b, cx, 1, mld, 'mt_nb')  # the campaign base this faction is bound to
    fb.op('Mov', dst=hnow, src=b.call('ent.Entity.get_lifeRatio', mbe_))
    # committed base-kill strike (bks.STRIKE[be] non-null and > 0): widen loss & S/E bars so 20 s of base-gun contact doesn't abort
    skv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(mbe_))
    fb.op('JNull', reg=skv, offset='mt_nb')
    fb.op('SafeCast', dst=q, src=skv)
    fb.op('JSLte', a=q, b=zero, offset='mt_nb')
    fb.op('Bool', dst=mt_sk, value=True)
    fb.label('mt_nb')
    fb.op('Mov', dst=po, src=mour)
    fb.op('Mov', dst=pe, src=men)
    fb.op('Mov', dst=h0, src=hnow)
    ms, mo_, me_, mh_ = (_global_map(fb, b, cx, n) for n in ('mbs', 'mbo', 'mbe', 'mbh'))
    sv = b.call('haxe.ds.ObjectMap.get', ms, fb.dyn(0))
    fb.op('JNull', reg=sv, offset='mt_ts')
    fb.op('SafeCast', dst=q, src=sv)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGt', a=q, b=b.const('f64', MARCH_TRADE_GAP), offset='mt_ts')
    _map_val(fb, b, cx, mo_, 0, 'mt_ts', dst=q)
    fb.op('JSLte', a=q, b=po, offset='mt_p1')
    fb.op('Mov', dst=po, src=q)
    fb.label('mt_p1')
    _map_val(fb, b, cx, me_, 0, 'mt_ts', dst=q)
    fb.op('JSLte', a=q, b=pe, offset='mt_p2')
    fb.op('Mov', dst=pe, src=q)
    fb.label('mt_p2')
    _map_val(fb, b, cx, mh_, 0, 'mt_ts', dst=h0)
    fb.label('mt_ts')
    b.call('haxe.ds.ObjectMap.set', ms, fb.dyn(0), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', mo_, fb.dyn(0), fb.dyn(po))
    b.call('haxe.ds.ObjectMap.set', me_, fb.dyn(0), fb.dyn(pe))
    b.call('haxe.ds.ObjectMap.set', mh_, fb.dyn(0), fb.dyn(h0))
    dlo, dle, dlh, cr = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Sub', dst=q, a=po, b=mour)
    fb.op('SDiv', dst=dlo, a=q, b=po)
    mt_loss = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=mt_loss, src=_ratio(fb, b, MARCH_TRADE_LOSS))
    fb.op('JFalse', cond=mt_sk, offset='mt_ls')
    fb.op('Mov', dst=mt_loss, src=_ratio(fb, b, MARCH_TRADE_STRIKE_LOSS))
    fb.label('mt_ls')
    fb.op('JSLt', a=dlo, b=mt_loss, offset='mt_ok')
    fb.op('Mov', dst=dle, src=zero)
    fb.op('JSLte', a=pe, b=zero, offset='mt_de')
    fb.op('Sub', dst=q, a=pe, b=men)
    fb.op('JSLte', a=q, b=zero, offset='mt_de')
    fb.op('SDiv', dst=dle, a=q, b=pe)
    fb.label('mt_de')
    fb.op('Sub', dst=dlh, a=h0, b=hnow)
    fb.op('JSGte', a=dlh, b=zero, offset='mt_dh')
    fb.op('Mov', dst=dlh, src=zero)
    fb.label('mt_dh')
    nn = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=nn, src=mnf)
    fb.op('JSGte', a=nn, b=b.const('f64', 1), offset='mt_nn')
    fb.op('Mov', dst=nn, src=b.const('f64', 1))
    fb.label('mt_nn')
    fb.op('Mul', dst=cr, a=dlh, b=b.const('f64', int(round(MARCH_TRADE_BASE * 100))))  # armies the base's damage pays for
    fb.op('SDiv', dst=cr, a=cr, b=nn)  # ... as a share of the stack
    fb.op('JSGte', a=cr, b=dle, offset='mt_cr')
    fb.op('Mov', dst=cr, src=dle)
    fb.label('mt_cr')
    fb.op('JSGte', a=cr, b=dlo, offset='mt_ok')  # the trade pays: the hold stands
    # a fight the stack still wins on the ground is no lost one: S lost more than E in shares, but the march members in the fight (within MARCH_JOIN_R,
    # the fighting armies counted: `min_`) still hold at least the visible enemy's power there. 20261218-153731 g5331: 18 armies lost 27 % of their peak,
    # Atreides' 15 lost 22 %, S 472k against E 458k; the go regrouped and released the 14 armies in contact to flee one by one. The shares say who bled
    # more, not who holds the field; a stack that is the weaker side now is the bad trade
    mt_e = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=mt_e, src=men)
    fb.op('JFalse', cond=mt_sk, offset='mt_en')
    fb.op('Mul', dst=mt_e, a=men, b=_ratio(fb, b, MARCH_TRADE_STRIKE_E))
    fb.label('mt_en')
    fb.op('JSGte', a=min_, b=mt_e, offset='mt_ok')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'mbbad'), fb.dyn(1), fb.dyn(t))
    # the stack that reads a bad trade leaves the fight as one body: this fight and every other warzone the march judges in these passes (the trade is
    # the faction's, the stamp is shared) read a deliberate 0 and the retreat latch holds it RETREAT_LATCH_T s (`rlatch`, retreat.py `_rt_latch`), which
    # outlives the go's release a moment later. Before, the release left each cluster to its own warzone balance: 20261218-153731 g5335, 14 armies in
    # three clusters of 3-5 read 49-53 % locally and went one by one (`retreat` x4 at g5341-5373 while the enemy's 323k-574k stood together)
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, 'rlatch', 1), fb.dyn(0), fb.dyn(t))
    fb.op('Mov', dst=bal, src=zero)
    fb.op('Bool', dst=zforce, value=True)
    _throttle(fb, b, cx, 'mtrd', 0, 5, 'mb_end')
    _log_ev(fb, b, cx, helpers, 'mtrd', [('f', fb.get(1, 'kind')), ('lost%', dlo), ('en%', dle), ('base%', dlh), ('pay%', cr),
                                         ('S', mour), ('Sin', min_), ('E', men), ('n', mnf)])
    fb.op('JAlways', offset='mb_end')
    fb.label('mt_ok')
