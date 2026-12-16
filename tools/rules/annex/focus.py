"""Autonomous Annex focus (docs/AI-POLICY.md "Annex focus"): one village the faction itself leans on while it races its own
Hegemony route, through the hooks the external capture goal already uses (rules/goals.py: map `goalfx`, the score weight
`goalw`, the Authority hold `goalhold`, the held-focus sweep that ends a record when its village is ours or gone).

`aimod_afocus(structures, faction, k, scores)` runs in the Annex target scores right before `goalw` (rules/annex/scoring.py).
The objective is `rules/research.py route_objective` (the same predicate as the cheaper-Annex research request): the
faction's response is lead or accelerate on the Hegemony route. Then, in an Annex scan of a faction without a focus, the
best valid candidate (score above 0: 0 is vanilla's invalid target) becomes its focus: a `goalfx` record with rev 0 (an
external goal's revision is 1 or more), weight AFOC_W, expiry AFOC_TTL s. Each later scan:
- an external focus (rev > 0) is never touched;
- our own focus whose village is still a valid candidate is kept and its expiry extended while the objective stands
  (the Authority wait clock hs / hq / hx of the record is kept with it: a refresh is not a new goal); when the objective
  is gone it lapses at its expiry;
- a scan with no valid candidate at all (a supply or retry block) changes nothing;
- our own focus whose village is not a candidate while others are (taken, out of reach, DMZ, not attackable) is dropped
  and the best candidate takes its place: only this dependent step is replaced, the objective stays.
Rows `afocus` (f, st set / drop, tgt village uid, sc its score) at each change. Original scores on any error: it only
adds a record, the weight and the hold are the goal hooks'."""
from rules.common import *  # noqa: F401,F403  thresholds and bytecode helpers
from rules.common import _global_map, _log_ev, _ratio, _state, _uid
from rules.research import route_objective


def _scan(fb, b, cx, res, n, head, done, tgt, cnt, found, best, bs):
    """Loop over the candidates (reg 0): cnt valid ones, `found` the target's score (tgt None: skip), best / bs the best."""
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    e = fb.reg(cx.t('ent.Entity'))
    sc = fb.reg(cx.t('f64'))
    b.loop_head(head)
    fb.op('JSGte', a=i, b=n, offset=done)
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset=head)
    fb.op('Mov', dst=e, src=s)
    sv = b.call('haxe.ds.ObjectMap.get', res, fb.dyn(e))
    fb.op('JNull', reg=sv, offset=head)
    fb.op('SafeCast', dst=sc, src=sv)
    fb.op('JSLte', a=sc, b=b.const('f64', 0), offset=head)
    fb.op('Add', dst=cnt, a=cnt, b=b.const('f64', 1))
    if tgt is not None:
        nt = _uid('afn')
        fb.op('JNotEq', a=b.cast(fb.get(e, '__uid'), 'i32'), b=tgt, offset=nt)
        fb.op('Mov', dst=found, src=sc)
        fb.label(nt)
    fb.op('JSLte', a=sc, b=bs, offset=head)
    fb.op('Mov', dst=bs, src=sc)
    fb.op('Mov', dst=best, src=e)
    fb.op('JAlways', offset=head)


def build_annex_focus(cx, helpers, new_ids):
    """aimod_afocus(structures, faction, k, scores) -> void for rules/annex/scoring.py (see module doc)."""
    orig = cx.fn('logic.ai.$HScoring.structures')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, [args[0], args[1], args[2], ft.ret.value], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    zero = b.const('i32', 0)
    guard = fb.try_()
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=zero, offset='end')
    for r in (0, 1, 3):
        fb.op('JNull', reg=r, offset='end')
    now = b.field(_state(fb, b, cx), 'time')
    fxm = _global_map(fb, b, cx, 'goalfx')
    fx = fb.reg(cx.t('dyn'))
    fb.op('Mov', dst=fx, src=b.call('haxe.ds.ObjectMap.get', fxm, fb.dyn(1)))
    n = b.field(0, 'length')
    cnt, found, bs = (fb.reg(cx.t('f64')) for _ in range(3))
    for r in (cnt, found, bs):
        fb.op('Mov', dst=r, src=b.const('f64', 0))
    best = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=best)
    fb.op('JNull', reg=fx, offset='choose')
    rev, tgt = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    exp = fb.reg(cx.t('f64'))
    fb.op('DynGet', dst=rev, obj=fx, field=cx.s('rev'))
    fb.op('JSGt', a=rev, b=zero, offset='end')   # an external goal is its owner's
    fb.op('DynGet', dst=tgt, obj=fx, field=cx.s('tgt'))
    fb.op('DynGet', dst=exp, obj=fx, field=cx.s('exp'))
    fb.op('JSGt', a=exp, b=now, offset='mine')
    b.call('haxe.ds.ObjectMap.remove', fxm, fb.dyn(1))   # our own, lapsed
    fb.op('JAlways', offset='choose')
    fb.label('mine')
    _scan(fb, b, cx, 3, n, 'afm', 'afm_d', tgt, cnt, found, best, bs)
    fb.label('afm_d')
    fb.op('JSGt', a=found, b=b.const('f64', 0), offset='keep')
    fb.op('JSLte', a=cnt, b=b.const('f64', 0), offset='end')   # a blocked scan: the record and its wait clock stay
    b.call('haxe.ds.ObjectMap.remove', fxm, fb.dyn(1))   # the village is no candidate while others are: replace it
    _log_ev(fb, b, cx, helpers, 'afocus', [('f', fb.get(1, 'kind')), ('st', 'drop'), ('tgt', tgt), ('sc', found)])
    fb.op('JAlways', offset='choose')
    fb.label('keep')
    route_objective(fb, b, cx, 1, 'end')   # objective gone: no refresh, the record lapses
    b.put(fx, 'exp', _plus(fb, b, cx, now, AFOC_TTL))
    fb.op('JAlways', offset='end')
    fb.label('choose')
    route_objective(fb, b, cx, 1, 'end')
    fb.op('Mov', dst=cnt, src=b.const('f64', 0))
    fb.op('Mov', dst=bs, src=b.const('f64', 0))
    _scan(fb, b, cx, 3, n, 'afc', 'afc_d', None, cnt, found, best, bs)
    fb.label('afc_d')
    fb.op('JNull', reg=best, offset='end')
    uid = b.cast(fb.get(best, '__uid'), 'i32')
    rec = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=rec)
    b.put(rec, 'k', fb.string('capture'))
    b.put(rec, 'tgt', uid)
    b.put(rec, 'exp', _plus(fb, b, cx, now, AFOC_TTL))
    b.put(rec, 'rev', b.const('i32', 0))
    b.put(rec, 'w', _ratio(fb, b, AFOC_W))
    b.put(rec, 'hi', b.const('i32', 0))
    b.put(rec, 'hs', b.const('f64', 0))   # the hold's progress clock (rules/goals.py _hold_open)
    b.put(rec, 'hq', b.const('f64', 0))
    b.put(rec, 'hx', b.const('i32', 0))
    b.call('haxe.ds.ObjectMap.set', fxm, fb.dyn(1), fb.dyn(rec))
    _log_ev(fb, b, cx, helpers, 'afocus', [('f', fb.get(1, 'kind')), ('st', 'set'), ('tgt', uid), ('sc', bs)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    new_ids.add(fid)
    return fid


def _plus(fb, b, cx, now, dt):
    r = fb.reg(cx.t('f64'))
    fb.op('Add', dst=r, a=now, b=b.const('f64', dt))
    return r
