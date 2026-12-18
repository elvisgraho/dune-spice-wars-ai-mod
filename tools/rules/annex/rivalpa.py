"""The Annex choice against a rival's running Peaceful Annexation (docs/AI-POLICY.md "Annex against a rival's Peaceful Annexation";
REVERSING "Is a rival's Peaceful Annexation of a village public?": a player sees it, so the AI may read it).

An Annex of ours that lands first changes the owner and aborts the rival's capture with a full refund (`onChangeOwner` -> `clear` ->
`doAbortCapture`); one that lands after the 150 s ends takes a village the rival already owns (6 days, not 1.5). `rival_race` is called
from `_annex_value` on the top candidate t1 (valuation.py, after the director's pressed village):
- no rival entry on t1: nothing changes;
- we land first (Authority eta + a free army's walk, `aimod_field` within the time left minus the neutral occupation): the race is
  worth it (the village and the rival's +Hegemony denied). An affordable t1 stays vanilla's pick; an unaffordable one stands (no `aswap`
  walk-away: the Authority comes in time);
- we cannot land in time: t1 drops just below t2, so no army is sent to lose the race (match 140258 Hay-ur: Authority 205 at g4815, walk
  and occupation to about g4937 against the rival's g4918). A Pillage that aborts it is raid's side (`capcontest`, `pa_near`).
Row `arace` (f, tgt, left s, eta s Authority, n free armies in time, w 1 win / 0 lost) once per ASCORE_T per faction."""
from rules.common import *  # noqa: F401,F403
from rules.common import _annex_cost, _log_ev, _ratio, _state, _throttle, _uid
from rules.annex.hold import authority_eta

PA_KIND = 'PeacefullyAnnex'  # `CaptureComponent.captures` entry kind (REVERSING "Peaceful annexation"); hegfinish.PA_KIND is the same
NONE_S = float(1 << 30)


def rival_pa_left(fb, b, cx, fac, s, now, left):
    """f64 register `left` = game s until the soonest running Peaceful Annexation of another faction on the ownerless village `s`
    (ent.Entity register) ends (0 when past its end); NONE_S when there is none."""
    fb.op('Mov', dst=left, src=b.const('f64', NONE_S))
    done, fl = _uid('rpd'), _uid('rpf')
    sv = b.as_a(fb.dyn(s), 'ent.Structure', done)
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', s), offset=done)
    pcc = b.cast(fb.get(sv, 'capture'), 'ent.comp.CaptureComponent')
    fb.op('JNull', reg=pcc, offset=done)
    facs = b.cast(fb.get(_state(fb, b, cx), 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=done)
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    st_, du, r = (fb.reg(cx.t('f64')) for _ in range(3))
    b.loop_head(fl)
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset=done)
    of = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=of, offset=fl)
    fb.op('JEq', a=of, b=fac, offset=fl)
    cap = b.call('ent.comp.CaptureComponent.get', pcc, of, fb.string(PA_KIND))
    fb.op('JNull', reg=cap, offset=fl)
    pv = fb.get(cap, 'startTime')
    fb.op('JNull', reg=pv, offset=fl)
    fb.op('SafeCast', dst=st_, src=pv)
    pv = fb.get(cap, 'duration')
    fb.op('JNull', reg=pv, offset=fl)
    fb.op('SafeCast', dst=du, src=pv)
    fb.op('Add', dst=r, a=st_, b=du)
    fb.op('Sub', dst=r, a=r, b=now)
    ok = _uid('rpz')
    fb.op('JSGte', a=r, b=b.const('f64', 0), offset=ok)
    fb.op('Mov', dst=r, src=b.const('f64', 0))
    fb.label(ok)
    fb.op('JSGte', a=r, b=left, offset=fl)
    fb.op('Mov', dst=left, src=r)
    fb.op('JAlways', offset=fl)
    fb.label(done)


def rival_race(fb, b, cx, helpers, fac, t1, sc2, now, res, hold, over):
    """On the top candidate t1 (ent.Entity register) with a rival's Peaceful Annexation running: fall through when there is none (or
    the race is won and t1 is payable now, vanilla's pick); jump to `hold` when it is won but the Authority is still short (the pick
    stands, no `aswap`); drop t1 in the score map `res` to 0.99 x `sc2` (f64 register, the 2nd candidate's score) and jump to
    `over` when it cannot land in time."""
    none, lost, won = _uid('rrn'), _uid('rrl'), _uid('rrw')  # `lost` + 'z' / `won` + 'h' are labels too
    left, eta, win = (fb.reg(cx.t('f64')) for _ in range(3))
    rival_pa_left(fb, b, cx, fac, t1, now, left)
    fb.op('JSGte', a=left, b=b.const('f64', NONE_S), offset=none)
    fb.op('Mov', dst=eta, src=authority_eta(fb, b, cx, fac, _annex_cost(fb, b, cx, b.cast(fb.dyn(t1), 'ent.Structure'), fac)))
    fb.op('Sub', dst=win, a=left, b=eta)
    fb.op('Sub', dst=win, a=win, b=b.const('f64', CAP_DAYS_NEUTRAL * CAP_DAY))  # the time left for a walk
    n = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n, src=b.const('i32', -1))
    fb.op('JSLte', a=win, b=b.const('f64', 0), offset=lost + 'z')
    arm = fb.reg(cx.t('hl.types.ArrayObj'))
    fak = fb.reg(cx.t('String'))  # the pool of an Annex order (rules/fieldable.py)
    fb.op('Mov', dst=fak, src=fb.string('Annex'))
    fb.op('Call4', dst=arm, fun=helpers['field'], arg0=fac, arg1=t1, arg2=win, arg3=fak)
    fb.op('JNull', reg=arm, offset=none)  # unknown: no change
    fb.op('Mov', dst=n, src=b.field(arm, 'length'))
    fb.op('JSGt', a=n, b=b.const('i32', 0), offset=won)
    fb.label(lost + 'z')
    q = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=q, a=sc2, b=_ratio(fb, b, 0.99))
    b.call('haxe.ds.ObjectMap.set', res, fb.dyn(t1), fb.dyn(q))
    _throttle(fb, b, cx, 'arace', fac, ASCORE_T, over)
    _log_ev(fb, b, cx, helpers, 'arace', [('f', fb.get(fac, 'kind')), ('tgt', t1), ('left', left), ('eta', eta), ('n', n),
                                          ('w', b.const('i32', 0))])
    fb.op('JAlways', offset=over)
    fb.label(won)
    fb.op('JSGt', a=eta, b=b.const('f64', 0), offset=won + 'h')
    fb.op('JAlways', offset=none)  # payable now: vanilla takes it
    fb.label(won + 'h')
    _throttle(fb, b, cx, 'arace', fac, ASCORE_T, hold)
    _log_ev(fb, b, cx, helpers, 'arace', [('f', fb.get(fac, 'kind')), ('tgt', t1), ('left', left), ('eta', eta), ('n', n),
                                          ('w', b.const('i32', 1))])
    fb.op('JAlways', offset=hold)
    fb.label(none)
