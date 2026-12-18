"""The force a siege order can really field (`aimod_field`), read by the launch gate's forecast (siege.emit_fc_ratio: gate 1d, the Annex
pick's power drop, capture mode) as its `units`, so our side is the armies the order can take, not every army that could walk there.

aimod_field(fac, s, T) -> ArrayObj of fac's armies that a siege order on s can take and that are there within T (aimod_eta):
- idle by the pick's own rule: aimod_free with vanilla getUnits' floors (life MIN_LIFE, supply MIN_SUPPLY; REVERSING "getUnits"):
  alive, in no order but a Patrol, not held by a claim above a siege (FREE_P), not a harvester: an army healing (Resupply order), in a
  hunt / raid / defense, held for a rally or a campaign is no part of it;
- not in a fight (siege-join leaves a fighting army out: micro owns it and it can't march);
- its walk passes vanilla's siege supply check (aimod_vsupd, the one siege-join and the raid launch ask).
Match 140258, Smugglers' Liberate of Hay-ur: the gate read ours 765k (every army that could walk there in the window, fc 186) and the
order took 11 armies worth 353k against 411k: the rest were fighting, healing, out of supply reach or claimed. Null on any error
(the forecast then counts every army in time, as before)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers


def build_field(cx, helpers, free):
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64')], cx.t('hl.types.ArrayObj'))
    b = B(fb)
    res = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=res)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    out = _new_array(fb, b, cx)
    arr, alen = _my_armies(fb, b, 0, 'ret')
    orders = b.field(b.field(b.field(0, 'aiController'), 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='end')
    j = fb.reg(cx.t('i32'))
    ae = fb.reg(cx.t('ent.Entity'))
    ok = fb.reg(cx.t('bool'))
    d = fb.reg(cx.t('f64'))
    a = _army_loop(fb, b, arr, alen, j, 'a', 'ret')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='a')
    fb.op('Mov', dst=ae, src=a)
    fb.op('Call2', dst=ok, fun=free, arg0=a, arg1=orders)
    fb.op('JFalse', cond=ok, offset='a')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='a')
    fb.op('Call3', dst=d, fun=helpers['eta'], arg0=0, arg1=ae, arg2=1)
    fb.op('JSGt', a=d, b=2, offset='a')
    fb.op('Call3', dst=ok, fun=helpers['vsupd'], arg0=0, arg1=a, arg2=1)
    fb.op('JFalse', cond=ok, offset='a')
    b.call('hl.types.ArrayObj.push', out, fb.dyn(a))
    fb.op('JAlways', offset='a')
    fb.label('ret')
    fb.op('Mov', dst=res, src=out)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()
