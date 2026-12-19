"""Delegated trade negotiation (`quoteTrade` and `commitTrade` v4 commands, docs/LLM-STEERING.md §3,
docs/REVERSING.md#checks-for-negotiated-offers).

- `build_quote_trade_cmd` (`cmd_quoteTrade`, gcap.cmd bit 2): read-only exact Normal resource quote (works with zero
  `tquote` rows; zero draft/spending/reservation; allows War & `ST_LEADER` with warnings; checks live tradability
  both ways, stock minus `TR_RESV` + `CN_PLG`, and `checkStartTrade`).
- `build_commit_trade_cmd` (`cmd_commitTrade`, gcap.cmd bit 4): firm 1-turn commitment via live `quoteId` OR direct
  canonical terms (`send` -> `TR_SEND`, `receive`/`accept` -> `TR_PRE`); idempotent on duplicate `decisionId`;
  reserves give goods in `TR_RESV` and releases once on send/consumption/expiry/failure.
- `build_trade_cmd_tick` (`aimod_tcmd`, before `aimod_treq`/`aimod_ttick`/`aimod_tgood`/`pdec`): reconciles directed-
  pair receipts (`TR_RCPT`), expires stale preapprovals (`TR_PRE`), services queued sends (`TR_SEND`) via `aimod_texec`.
- Exact single-decision hooks for `rules/trade.py` and `rules/dipobs.py`: shared reservations, final draft item-for-item
  validation, pre-send directed-pair receipt with full float `ot`, single-use reversed incoming preapproval, and
  single-decision `dlead` bypass (still logs `dlead` warning, consumes once, never leaks)."""
from rules.common import *  # noqa: F401,F403
from rules.bkstate import (LATE_HEG, LATE_KEEP, TR_AUTH, TR_DID, TR_PRE, TR_QUOTES, TR_RCPT, TR_RESV,
                           TR_SEND, TR_SEND_CTX, TR_SEQ, V_RESP, V_TGT)
from rules.councilobj import inf_reserve
from rules.councilpledge import CN_PLG, _int_field, _nonempty_str, _str_map
from rules.goals import _only_fields, _typeof
from rules.pairs import ST_LEADER, _pair_map, _reasons

T_OBJECT, T_CLASS = 4, 6
C_DRAFT_MISMATCH = -9

TRADABLE_RES_IDX = (('Spice', 0), ('Solari', 1), ('Plascrete', 2), ('Manpower', 3), ('FuelCell', 4),
                    ('Water', 5), ('Knowledge', 9), ('Influence', 10), ('Intel', 54))
QUOTE_ACTION_KEYS = ('kind', 'peer', 'to', 'give', 'ask', 'direction', 'style', 'treaties')
COMMIT_ACTION_KEYS = ('kind', 'quoteId', 'peer', 'to', 'give', 'ask', 'direction', 'style', 'treaties', 'maxAttempts')
LEG_KEYS = ('res', 'qty')
LEAD_RESP_NAMES = ('intervene', 'disrupt', 'deny')


def _nul(fb, t):
    r = fb.reg(t)
    fb.op('Null', dst=r)
    return r


def _f(fb, cx):
    return fb.reg(cx.t('f64'))


def _i(fb, cx):
    return fb.reg(cx.t('i32'))


def _puts(b, obj, items):
    for k, v in items:
        b.put(obj, k, v)


def _gets(fb, cx, obj, items):
    for k, dst in items:
        fb.op('DynGet', dst=dst, obj=obj, field=cx.s(k))


def _str_cmp(fb, b, s_reg, other):
    rhs = fb.dyn(fb.string(other) if isinstance(other, str) else other)
    return b.call('String.__compare', s_reg, rhs)


def _as_array(fb, b, cx, raw, dst, bad):
    """hl.types.ArrayDyn register `dst` from dyn `raw`, else jump to `bad` (safe against wrong class)."""
    fb.op('JNull', reg=raw, offset=bad)
    fb.op('JNotEq', a=_typeof(fb, b, raw), b=b.const('i32', T_CLASS), offset=bad)
    a = _nul(fb, cx.t('hl.types.ArrayDyn'))
    trap = fb.try_()
    fb.op('Mov', dst=a, src=b.cast(raw, 'hl.types.ArrayDyn'))
    fb.end_try(trap)
    fb.op('JNull', reg=a, offset=bad)
    fb.op('Mov', dst=dst, src=a)


def _res_idx_of(fb, b, cx, res_str, dst_i32, bad):
    """Write engine resource row index for `res_str` into i32 `dst_i32`, else jump to `bad`."""
    zi, ok = b.const('i32', 0), _uid('rix')
    for name, idx in TRADABLE_RES_IDX:
        nx = _uid('rin')
        fb.op('JNotEq', a=_str_cmp(fb, b, res_str, name), b=zi, offset=nx)
        fb.op('Mov', dst=dst_i32, src=b.const('i32', idx))
        fb.op('JAlways', offset=ok)
        fb.label(nx)
    fb.op('JAlways', offset=bad)
    fb.label(ok)


def _listed_res(fb, b, cx, sender, other, name, no):
    """Jump to `no` unless resource id `name` (String) is in `Faction.getTradableResources(sender, other)`."""
    lp = _uid('tpl')
    arr = b.call('ent.Faction.getTradableResources', sender, other)
    fb.op('JNull', reg=arr, offset=no)
    n, i = b.field(arr, 'length'), b.const('i32', 0)
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=n, offset=no)
    e = b.call('hl.types.ArrayObj.getDyn', arr, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset=lp)
    idr = fb.get(e, 'id')
    fb.op('JNull', reg=idr, offset=lp)
    fb.op('JNotEq', a=_str_cmp(fb, b, b.call('$Std.string', idr), name), b=b.const('i32', 0), offset=lp)


def _next_att(fb, b, cx, fac):
    """Allocate a unique monotonic per-faction i32 local attempt ID in `TR_SEQ[fac]`."""
    sm, att, miss = _global_map(fb, b, cx, TR_SEQ), _i(fb, cx), _uid('na0')
    fb.op('Mov', dst=att, src=b.const('i32', 0))
    v = b.call('haxe.ds.ObjectMap.get', sm, fb.dyn(fac))
    fb.op('JNull', reg=v, offset=miss)
    fb.op('SafeCast', dst=att, src=v)
    fb.label(miss)
    fb.op('Add', dst=att, a=att, b=b.const('i32', 1))
    b.call('haxe.ds.ObjectMap.set', sm, fb.dyn(fac), fb.dyn(att))
    return att


def _log_gcmd(fb, b, cx, helpers, fac, did, rev, pol, kind_s, stage, why, edid, qid, to_s, dir_s,
              gv1, gq1, gv2, gq2, av, aq, dl, warn, att, ot):
    """Emit one uniform trade `gcmd` row (full float `dl` and `ot` kept as dyn `num`, never truncated to int)."""
    _log_ev(fb, b, cx, helpers, 'gcmd', [
        ('f', fb.get(fac, 'kind')), ('did', did), ('rev', rev), ('pol', pol), ('kind', kind_s), ('stage', stage),
        ('why', why), ('edid', edid), ('qid', qid), ('to', to_s), ('dir', dir_s), ('gv', gv1), ('gq', gq1),
        ('gv2', gv2), ('gq2', gq2), ('av', av), ('aq', aq), ('dl', dl, 'num'), ('warn', warn), ('att', att),
        ('ot', ot, 'num'),
    ])


def _resv_get(fb, b, cx, fac, res_str, dst_f64):
    """f64 `dst_f64` = active trade reservation of `res_str` (String) for `fac` in `TR_RESV`, else 0.0."""
    fb.op('Mov', dst=dst_f64, src=b.const('f64', 0))
    done = _uid('rgd')
    rm = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, TR_RESV), fb.dyn(fac))
    fb.op('JNull', reg=rm, offset=done)
    v = b.call('haxe.ds.StringMap.get', b.cast(rm, 'haxe.ds.StringMap'), res_str)
    fb.op('JNull', reg=v, offset=done)
    fb.op('SafeCast', dst=dst_f64, src=v)
    fb.label(done)


def _resv_add(fb, b, cx, fac, res_str, delta_f64):
    """Add `delta_f64` to `TR_RESV[fac][res_str]`, removing key when <= 0.0."""
    sm, cur, l0, l1, done = _str_map(fb, b, cx, TR_RESV, fac), _f(fb, cx), _uid('ra0'), _uid('ra1'), _uid('rad')
    fb.op('Mov', dst=cur, src=b.const('f64', 0))
    v = b.call('haxe.ds.StringMap.get', sm, res_str)
    fb.op('JNull', reg=v, offset=l0)
    fb.op('SafeCast', dst=cur, src=v)
    fb.label(l0)
    fb.op('Add', dst=cur, a=cur, b=delta_f64)
    fb.op('JSGt', a=cur, b=b.const('f64', 0), offset=l1)
    b.call('haxe.ds.StringMap.remove', sm, res_str)
    fb.op('JAlways', offset=done)
    fb.label(l1)
    b.call('haxe.ds.StringMap.set', sm, res_str, fb.dyn(cur))
    fb.label(done)


def _release_rsv(fb, b, cx, fac, rec_obj):
    """Release reserved give leg(s) of commitment/preapproval `rec_obj` once (`rec.rsv == 1 -> 0`)."""
    done, no2, rsv_i = _uid('rrx'), _uid('rr2'), _i(fb, cx)
    fb.op('DynGet', dst=rsv_i, obj=rec_obj, field=cx.s('rsv'))
    fb.op('JEq', a=rsv_i, b=b.const('i32', 0), offset=done)
    b.put(rec_obj, 'rsv', b.const('i32', 0))
    g1, q1, neg1 = fb.reg(cx.t('String')), _f(fb, cx), _f(fb, cx)
    _gets(fb, cx, rec_obj, (('gv1', g1), ('gq1', q1)))
    fb.op('Sub', dst=neg1, a=b.const('f64', 0), b=q1)
    _resv_add(fb, b, cx, fac, g1, neg1)
    g2d = fb.get(rec_obj, 'gv2')
    fb.op('JNull', reg=g2d, offset=no2)
    g2 = b.cast(g2d, 'String')
    fb.op('JEq', a=_str_cmp(fb, b, g2, '-'), b=b.const('i32', 0), offset=no2)
    q2, neg2 = _f(fb, cx), _f(fb, cx)
    fb.op('DynGet', dst=q2, obj=rec_obj, field=cx.s('gq2'))
    fb.op('Sub', dst=neg2, a=b.const('f64', 0), b=q2)
    _resv_add(fb, b, cx, fac, g2, neg2)
    fb.label(no2)
    fb.label(done)


def _pledge_inf_claim(fb, b, cx, fac, st, dst_f64):
    """f64 `dst_f64` = unpaid Influence claimed by an active `CN_PLG` vote pledge for the upcoming council, else 0.0."""
    zero, done, rec_path = b.const('f64', 0), _uid('pid'), _uid('pir')
    fb.op('Mov', dst=dst_f64, src=zero)
    pm_raw = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CN_PLG), fb.dyn(fac))
    fb.op('JNull', reg=pm_raw, offset=done)
    lm = b.field(st, 'landsraad')
    fb.op('JNull', reg=lm, offset=done)
    nxt = _i(fb, cx)
    fb.op('Add', dst=nxt, a=b.call('logic.state.LandsraadManager.get_currentCouncilNumber', lm), b=b.const('i32', 1))
    plg = b.call('haxe.ds.StringMap.get', b.cast(pm_raw, 'haxe.ds.StringMap'), b.call('$Std.string', fb.dyn(nxt)))
    fb.op('JNull', reg=plg, offset=done)
    cmt, placed = _i(fb, cx), _i(fb, cx)
    _gets(fb, cx, plg, (('cmt', cmt), ('placed', placed)))
    fb.op('JNotEq', a=cmt, b=b.const('i32', 0), offset=done)
    fb.op('JEq', a=placed, b=b.const('i32', 0), offset=rec_path)
    cost_i = _i(fb, cx)
    fb.op('DynGet', dst=cost_i, obj=plg, field=cx.s('cost'))
    fb.op('ToSFloat', dst=dst_f64, src=cost_i)
    fb.op('JSGt', a=dst_f64, b=zero, offset=done)
    fb.op('Mov', dst=dst_f64, src=zero)
    fb.op('JAlways', offset=done)
    fb.label(rec_path)
    vo_i, vof, cv, cvok = _i(fb, cx), _f(fb, cx), _f(fb, cx), _uid('pic')
    fb.op('DynGet', dst=vo_i, obj=plg, field=cx.s('vo'))
    fb.op('ToSFloat', dst=vof, src=vo_i)
    fb.op('Mov', dst=cv, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', CN_RES_VOTE)))
    fb.op('JSGte', a=cv, b=zero, offset=cvok)
    fb.op('Mov', dst=cv, src=zero)
    fb.label(cvok)
    fb.op('Sub', dst=dst_f64, a=vof, b=cv)
    fb.op('JSGt', a=dst_f64, b=zero, offset=done)
    fb.op('Mov', dst=dst_f64, src=zero)
    fb.label(done)


def _avail_stock(fb, b, cx, fac, st, res_str, res_idx, dst_f64):
    """f64 `dst_f64` = live stock of `res_str` minus active `TR_RESV` and (for Influence) active `CN_PLG` claim."""
    rsv, plc, ninf = _f(fb, cx), _f(fb, cx), _uid('avi')
    fb.op('Mov', dst=dst_f64, src=b.call('ent.Faction.getResource', fac, res_idx))
    _resv_get(fb, b, cx, fac, res_str, rsv)
    fb.op('Sub', dst=dst_f64, a=dst_f64, b=rsv)
    fb.op('JNotEq', a=res_idx, b=b.const('i32', RES_INFLUENCE), offset=ninf)
    _pledge_inf_claim(fb, b, cx, fac, st, plc)
    fb.op('Sub', dst=dst_f64, a=dst_f64, b=plc)
    fb.label(ninf)


def emit_trade_resv_res(fb, b, cx, fac, res_name, dst_f64):
    """Exported for rules/tradegoods.py: f64 `dst_f64` = active trade reservation for literal `res_name`."""
    _resv_get(fb, b, cx, fac, fb.string(res_name), dst_f64)


def emit_trade_resv_by_idx(fb, b, cx, fac, idx_reg, dst_f64):
    """Exported for rules/trade.py `build_trade_give`: f64 `dst_f64` = active trade reservation for `idx_reg`."""
    fb.op('Mov', dst=dst_f64, src=b.const('f64', 0))
    done = _uid('rbd')
    rm = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, TR_RESV), fb.dyn(fac))
    fb.op('JNull', reg=rm, offset=done)
    sm = b.cast(rm, 'haxe.ds.StringMap')
    for name, idx in TRADABLE_RES_IDX:
        nx = _uid('rbn')
        fb.op('JNotEq', a=idx_reg, b=b.const('i32', idx), offset=nx)
        v = b.call('haxe.ds.StringMap.get', sm, fb.string(name))
        fb.op('JNull', reg=v, offset=done)
        fb.op('SafeCast', dst=dst_f64, src=v)
        fb.op('JAlways', offset=done)
        fb.label(nx)
    fb.label(done)


def emit_trade_resv_incoming(fb, b, cx, fac, pay_l, why_reg, act_lbl):
    """Exported for rules/trade.py `build_trade_incoming`: refuse an ordinary incoming offer eating into `TR_RESV`."""
    done, lp = _uid('rid'), _uid('ril')
    rm = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, TR_RESV), fb.dyn(fac))
    fb.op('JNull', reg=rm, offset=done)
    sm = b.cast(rm, 'haxe.ds.StringMap')
    fb.op('JNull', reg=pay_l, offset=done)
    n, i = b.field(pay_l, 'length'), b.const('i32', 0)
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=n, offset=done)
    e = b.call('hl.types.ArrayObj.getDyn', pay_l, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset=lp)
    rd, qd = fb.get(e, 'res'), fb.get(e, 'qty')
    fb.op('JNull', reg=rd, offset=lp)
    fb.op('JNull', reg=qd, offset=lp)
    rs = b.cast(rd, 'String')
    rv = b.call('haxe.ds.StringMap.get', sm, rs)
    fb.op('JNull', reg=rv, offset=lp)
    rf, qf, stk, ridx = _f(fb, cx), _f(fb, cx), _f(fb, cx), _i(fb, cx)
    fb.op('SafeCast', dst=rf, src=rv)
    fb.op('JSLte', a=rf, b=b.const('f64', 0), offset=lp)
    fb.op('SafeCast', dst=qf, src=qd)
    _res_idx_of(fb, b, cx, rs, ridx, lp)
    fb.op('Sub', dst=stk, a=b.call('ent.Faction.getResource', fac, ridx), b=qf)
    fb.op('JSGte', a=stk, b=rf, offset=lp)
    fb.op('Mov', dst=why_reg, src=fb.string('held'))
    fb.op('JAlways', offset=act_lbl)
    fb.label(done)


def _check_style_treaties(fb, b, cx, act, why_reg, bad):
    """Validate optional `style == 'Normal'` and optional `treaties == []` on dyn `act`."""
    zi, st_ok, tr_ok = b.const('i32', 0), _uid('sto'), _uid('tro')
    fb.op('Mov', dst=why_reg, src=fb.string('style'))
    stv = fb.get(act, 'style')
    fb.op('JNull', reg=stv, offset=st_ok)
    sts = fb.reg(cx.t('String'))
    _nonempty_str(fb, b, cx, stv, sts, bad)
    fb.op('JNotEq', a=_str_cmp(fb, b, sts, 'Normal'), b=zi, offset=bad)
    fb.label(st_ok)
    fb.op('Mov', dst=why_reg, src=fb.string('treaty'))
    trv = fb.get(act, 'treaties')
    fb.op('JNull', reg=trv, offset=tr_ok)
    tarr = fb.reg(cx.t('hl.types.ArrayDyn'))
    _as_array(fb, b, cx, trv, tarr, bad)
    fb.op('JNotEq', a=b.call('hl.types.ArrayDyn.get_length', tarr), b=zi, offset=bad)
    fb.label(tr_ok)


def _parse_leg(fb, b, cx, arr, idx, dst_res, dst_qty, why_reg, bad):
    """Parse `arr[idx]` as `{res: String(tradable), qty: int 1..1e9}` into `(dst_res, dst_qty)`."""
    e = b.call('hl.types.ArrayDyn.getDyn', arr, b.const('i32', idx))
    fb.op('Mov', dst=why_reg, src=fb.string('shape'))
    fb.op('JNull', reg=e, offset=bad)
    fb.op('JNotEq', a=_typeof(fb, b, e), b=b.const('i32', T_OBJECT), offset=bad)
    _only_fields(fb, b, cx, e, LEG_KEYS, bad)
    fb.op('Mov', dst=why_reg, src=fb.string('resource'))
    _nonempty_str(fb, b, cx, fb.get(e, 'res'), dst_res, bad)
    _res_idx_of(fb, b, cx, dst_res, _i(fb, cx), bad)
    fb.op('Mov', dst=why_reg, src=fb.string('qty'))
    _int_field(fb, b, cx, e, 'qty', dst_qty, bad)
    fb.op('JSLt', a=dst_qty, b=b.const('i32', 1), offset=bad)
    fb.op('JSGt', a=dst_qty, b=b.const('i32', 1000000000), offset=bad)


def _parse_give_array(fb, b, cx, raw, gv1, gq1, gv2, gq2, why_reg, bad):
    """Parse `give` array (length 1..2, distinct resources, sorted alphabetically) into `(gv1, gq1, gv2, gq2)`."""
    zi, one, two, g1_only = b.const('i32', 0), b.const('i32', 1), b.const('i32', 2), _uid('g1o')
    fb.op('Mov', dst=why_reg, src=fb.string('shape'))
    garr = fb.reg(cx.t('hl.types.ArrayDyn'))
    _as_array(fb, b, cx, raw, garr, bad)
    gn = b.call('hl.types.ArrayDyn.get_length', garr)
    fb.op('JSLt', a=gn, b=one, offset=bad)
    fb.op('JSGt', a=gn, b=two, offset=bad)
    _parse_leg(fb, b, cx, garr, 0, gv1, gq1, why_reg, bad)
    fb.op('Mov', dst=gv2, src=fb.string('-'))
    fb.op('Mov', dst=gq2, src=zi)
    fb.op('JEq', a=gn, b=one, offset=g1_only)
    _parse_leg(fb, b, cx, garr, 1, gv2, gq2, why_reg, bad)
    fb.op('Mov', dst=why_reg, src=fb.string('shape'))
    cmp12 = _str_cmp(fb, b, gv1, gv2)
    fb.op('JEq', a=cmp12, b=zi, offset=bad)
    fb.op('JSLt', a=cmp12, b=zi, offset=g1_only)
    ts, tq = fb.reg(cx.t('String')), _i(fb, cx)
    fb.op('Mov', dst=ts, src=gv1)
    fb.op('Mov', dst=gv1, src=gv2)
    fb.op('Mov', dst=gv2, src=ts)
    fb.op('Mov', dst=tq, src=gq1)
    fb.op('Mov', dst=gq1, src=gq2)
    fb.op('Mov', dst=gq2, src=tq)
    fb.label(g1_only)


def _parse_dir(fb, b, cx, raw_v, dst_dir, why_reg, bad):
    """Parse `direction` in `'send'` | `'receive'` | `'accept'` (canonicalized to `'receive'`)."""
    zi, d_rcv, d_acc, d_ok = b.const('i32', 0), _uid('drs'), _uid('dra'), _uid('dro')
    fb.op('Mov', dst=why_reg, src=fb.string('direction'))
    raw_d = fb.reg(cx.t('String'))
    _nonempty_str(fb, b, cx, raw_v, raw_d, bad)
    fb.op('JNotEq', a=_str_cmp(fb, b, raw_d, 'send'), b=zi, offset=d_rcv)
    fb.op('Mov', dst=dst_dir, src=fb.string('send'))
    fb.op('JAlways', offset=d_ok)
    fb.label(d_rcv)
    fb.op('JNotEq', a=_str_cmp(fb, b, raw_d, 'receive'), b=zi, offset=d_acc)
    fb.op('Mov', dst=dst_dir, src=fb.string('receive'))
    fb.op('JAlways', offset=d_ok)
    fb.label(d_acc)
    fb.op('JNotEq', a=_str_cmp(fb, b, raw_d, 'accept'), b=zi, offset=bad)
    fb.op('Mov', dst=dst_dir, src=fb.string('receive'))
    fb.label(d_ok)


def _parse_ask_array(fb, b, cx, raw, av, aq, why_reg, bad):
    """Parse 1-element `ask` array into `(av, aq)`."""
    fb.op('Mov', dst=why_reg, src=fb.string('shape'))
    aarr = fb.reg(cx.t('hl.types.ArrayDyn'))
    _as_array(fb, b, cx, raw, aarr, bad)
    fb.op('JNotEq', a=b.call('hl.types.ArrayDyn.get_length', aarr), b=b.const('i32', 1), offset=bad)
    _parse_leg(fb, b, cx, aarr, 0, av, aq, why_reg, bad)


def _parse_trade_terms(fb, b, cx, act, peer_s, dir_s, gv1, gq1, gv2, gq2, av, aq, why_reg, bad):
    """Validate and extract canonical Normal resource trade terms from dyn `act`."""
    zi, has_to, p_ok = b.const('i32', 0), _uid('pto'), _uid('pok')
    fb.op('Mov', dst=why_reg, src=fb.string('target'))
    pv, tv = fb.get(act, 'peer'), fb.get(act, 'to')
    fb.op('JNull', reg=pv, offset=has_to)
    fb.op('JNotNull', reg=tv, offset=bad)
    _nonempty_str(fb, b, cx, pv, peer_s, bad)
    fb.op('JAlways', offset=p_ok)
    fb.label(has_to)
    _nonempty_str(fb, b, cx, tv, peer_s, bad)
    fb.label(p_ok)
    _parse_dir(fb, b, cx, fb.get(act, 'direction'), dir_s, why_reg, bad)
    _check_style_treaties(fb, b, cx, act, why_reg, bad)
    _parse_give_array(fb, b, cx, fb.get(act, 'give'), gv1, gq1, gv2, gq2, why_reg, bad)
    _parse_ask_array(fb, b, cx, fb.get(act, 'ask'), av, aq, why_reg, bad)
    fb.op('Mov', dst=why_reg, src=fb.string('shape'))
    fb.op('JEq', a=_str_cmp(fb, b, av, gv1), b=zi, offset=bad)
    fb.op('JEq', a=_str_cmp(fb, b, av, gv2), b=zi, offset=bad)


def _terms_fp(fb, b, cx, peer_s, dir_s, gv1, gq1, gv2, gq2, av, aq):
    """Canonical terms fingerprint String: `peer|dir|gv1:gq1|gv2:gq2|av:aq|Normal`."""
    sep, col = fb.string('|'), fb.string(':')
    parts = (peer_s, sep, dir_s, sep, gv1, col, b.call('$Std.string', fb.dyn(gq1)), sep,
             gv2, col, b.call('$Std.string', fb.dyn(gq2)), sep, av, col, b.call('$Std.string', fb.dyn(aq)),
             fb.string('|Normal'))
    s = parts[0]
    for p in parts[1:]:
        s = b.call('$String.__add__', s, p)
    return s


def _check_did_dup(fb, b, cx, fac, did, rec, kind_lit, tfp, res, edid, live_lbl, conf_lbl, end_lbl):
    """Check `TR_DID[fac][did]`: jump to `live_lbl` if new, return `'dupcmd'` -> `end_lbl` if identical, else `conf_lbl`."""
    zi = b.const('i32', 0)
    did_map = _str_map(fb, b, cx, TR_DID, fac)
    did_key = b.call('$Std.string', fb.dyn(did))
    old_d = b.call('haxe.ds.StringMap.get', did_map, did_key)
    fb.op('JNull', reg=old_d, offset=live_lbl)
    old_k, old_tfp, old_st = fb.reg(cx.t('String')), fb.reg(cx.t('String')), fb.reg(cx.t('String'))
    _gets(fb, cx, old_d, (('kind', old_k), ('tfp', old_tfp), ('st', old_st)))
    dc = _uid('ddc')
    fb.op('JNotEq', a=_str_cmp(fb, b, old_k, kind_lit), b=zi, offset=dc)
    fb.op('JNotEq', a=_str_cmp(fb, b, tfp, old_tfp), b=zi, offset=dc)
    b.put(rec, 'ph', old_st)
    fb.op('Mov', dst=res, src=fb.string('dupcmd'))
    fb.op('JAlways', offset=end_lbl)
    fb.label(dc)
    fb.op('Mov', dst=edid, src=did)
    fb.op('Mov', dst=res, src=fb.string('conflict'))
    fb.op('JAlways', offset=conf_lbl)
    return did_map, did_key


def _find_peer(fb, b, cx, st, fac, peer_s, dst_fac, bad):
    """Resolve living peer `ent.Faction` != `fac` whose `kind == peer_s` into `dst_fac`, else jump to `bad`."""
    zi, i, lp, dn = b.const('i32', 0), _i(fb, cx), _uid('fpl'), _uid('fpd')
    fb.op('Null', dst=dst_fac)
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=bad)
    fb.op('Mov', dst=i, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=b.field(facs, 'length'), offset=dn)
    c = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=c, offset=lp)
    fb.op('JNotEq', a=_str_cmp(fb, b, b.cast(fb.get(c, 'kind'), 'String'), peer_s), b=zi, offset=lp)
    fb.op('Mov', dst=dst_fac, src=c)
    fb.label(dn)
    fb.op('JNull', reg=dst_fac, offset=bad)
    fb.op('JEq', a=dst_fac, b=fac, offset=bad)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', dst_fac), offset=bad)


def _compute_warn(fb, b, cx, st, fac, peer, stance_fid, gap_fid, gv1, gq1, gv2, gq2, dst_warn):
    """Non-blocking warning string (`none` or `leader`/`war`/`reserve` joined by `+`) for legal delegated trades."""
    zi, zero, one_f = b.const('i32', 0), b.const('f64', 0), b.const('f64', 1)
    bits = _i(fb, cx)
    fb.op('Mov', dst=bits, src=zi)
    l_hit, l_heg, l_end, w_end, r_hit, r_end, w_done = (_uid(p) for p in ('wlh', 'wl2', 'wle', 'wwe', 'wrh', 'wre', 'wdn'))
    stc = _i(fb, cx)
    fb.op('Call2', dst=stc, fun=stance_fid, arg0=fac, arg1=peer)
    fb.op('JEq', a=stc, b=b.const('i32', ST_LEADER), offset=l_hit)
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, V_TGT), fb.dyn(fac))
    fb.op('JNull', reg=tv, offset=l_heg)
    fb.op('JNotEq', a=b.cast(tv, 'ent.Faction'), b=peer, offset=l_heg)
    rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, V_RESP), fb.dyn(fac))
    fb.op('JNull', reg=rv, offset=l_heg)
    rs = b.cast(rv, 'String')
    for nm in LEAD_RESP_NAMES:
        fb.op('JEq', a=_str_cmp(fb, b, rs, nm), b=zi, offset=l_hit)
    fb.label(l_heg)
    ph = b.call('ent.Faction.getResource', peer, b.const('i32', 7))
    fb.op('JSLt', a=ph, b=b.const('f64', LATE_HEG * LATE_KEEP), offset=l_end)
    fb.op('JSGte', a=b.call('ent.Faction.getResource', fac, b.const('i32', 7)), b=ph, offset=l_end)
    fb.label(l_hit)
    fb.op('Add', dst=bits, a=bits, b=b.const('i32', 1))
    fb.label(l_end)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, peer), offset=w_end)
    fb.op('Add', dst=bits, a=bits, b=b.const('i32', 2))
    fb.label(w_end)
    rsv = _f(fb, cx)
    inf_reserve(fb, b, cx, fac, rsv)
    for gv, gq in ((gv1, gq1), (gv2, gq2)):
        sk, nsp, nin = _uid('wrs'), _uid('wrp'), _uid('wri')
        fb.op('JEq', a=_str_cmp(fb, b, gv, '-'), b=zi, offset=sk)
        qf = _f(fb, cx)
        fb.op('ToSFloat', dst=qf, src=gq)
        fb.op('JNotEq', a=_str_cmp(fb, b, gv, 'Spice'), b=zi, offset=nsp)
        gx, neg = _f(fb, cx), _f(fb, cx)
        fb.op('Sub', dst=neg, a=zero, b=qf)
        fb.op('Call3', dst=gx, fun=gap_fid, arg0=fac, arg1=neg, arg2=one_f)
        fb.op('JSGt', a=gx, b=zero, offset=r_hit)
        fb.op('JAlways', offset=sk)
        fb.label(nsp)
        fb.op('JNotEq', a=_str_cmp(fb, b, gv, 'Influence'), b=zi, offset=nin)
        left = _f(fb, cx)
        fb.op('Sub', dst=left, a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)), b=qf)
        fb.op('JSLt', a=left, b=rsv, offset=r_hit)
        fb.label(nin)
        fb.label(sk)
    fb.op('JAlways', offset=r_end)
    fb.label(r_hit)
    fb.op('Add', dst=bits, a=bits, b=b.const('i32', 4))
    fb.label(r_end)
    fb.op('Mov', dst=dst_warn, src=fb.string('none'))
    for idx, label in enumerate(('leader', 'war', 'leader+war', 'reserve', 'leader+reserve', 'war+reserve',
                                 'leader+war+reserve'), 1):
        nx = _uid('wnx')
        fb.op('JNotEq', a=bits, b=b.const('i32', idx), offset=nx)
        fb.op('Mov', dst=dst_warn, src=fb.string(label))
        fb.op('JAlways', offset=w_done)
        fb.label(nx)
    fb.label(w_done)


def _item_eq(fb, b, cx, item_dyn, expect_res, expect_qty_f64, no):
    """Fall through iff trade list entry `item_dyn` has `res == expect_res` and `|qty - expect_qty_f64| < 0.01`."""
    fb.op('JNull', reg=item_dyn, offset=no)
    rd, qd = fb.get(item_dyn, 'res'), fb.get(item_dyn, 'qty')
    fb.op('JNull', reg=rd, offset=no)
    fb.op('JNull', reg=qd, offset=no)
    fb.op('JNotEq', a=_str_cmp(fb, b, b.cast(rd, 'String'), expect_res), b=b.const('i32', 0), offset=no)
    qf, diff = _f(fb, cx), _f(fb, cx)
    fb.op('SafeCast', dst=qf, src=qd)
    fb.op('Sub', dst=diff, a=qf, b=expect_qty_f64)
    fb.op('JSGt', a=diff, b=b.const('f64', 0.01), offset=no)
    fb.op('JSLt', a=diff, b=b.const('f64', -0.01), offset=no)


def _side_matches(fb, b, cx, trade_dyn, side_name, r1, q1_f64, r2_or_none, q2_f64, no):
    """Fall through iff `trade[side_name].list` matches exact `(r1, q1)` (and optional `(r2, q2)` in either order)."""
    zi, one, two = b.const('i32', 0), b.const('i32', 1), b.const('i32', 2)
    lst = b.cast(fb.get(trade_dyn, side_name, 'list'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=lst, offset=no)
    n = b.field(lst, 'length')
    if r2_or_none is None:
        fb.op('JNotEq', a=n, b=one, offset=no)
        _item_eq(fb, b, cx, b.call('hl.types.ArrayObj.getDyn', lst, zi), r1, q1_f64, no)
        return
    two_l, ok_l, swap_l = _uid('sm2'), _uid('smo'), _uid('sms')
    fb.op('JNotEq', a=_str_cmp(fb, b, r2_or_none, '-'), b=zi, offset=two_l)
    fb.op('JNotEq', a=n, b=one, offset=no)
    _item_eq(fb, b, cx, b.call('hl.types.ArrayObj.getDyn', lst, zi), r1, q1_f64, no)
    fb.op('JAlways', offset=ok_l)
    fb.label(two_l)
    fb.op('JNotEq', a=n, b=two, offset=no)
    e0, e1 = b.call('hl.types.ArrayObj.getDyn', lst, zi), b.call('hl.types.ArrayObj.getDyn', lst, one)
    _item_eq(fb, b, cx, e0, r1, q1_f64, swap_l)
    _item_eq(fb, b, cx, e1, r2_or_none, q2_f64, swap_l)
    fb.op('JAlways', offset=ok_l)
    fb.label(swap_l)
    _item_eq(fb, b, cx, e0, r2_or_none, q2_f64, no)
    _item_eq(fb, b, cx, e1, r1, q1_f64, no)
    fb.label(ok_l)


def _trade_matches_terms(fb, b, cx, trade_dyn, expect_send, expect_recv,
                         s_r1, s_q1, s_r2, s_q2, r_r1, r_q1, r_r2, r_q2, no):
    """Shared exact matcher: verifies parties, zero treaties/agents, and exact item-for-item resource lists."""
    zi, k = b.const('i32', 0), _i(fb, cx)
    fb.op('JNull', reg=trade_dyn, offset=no)
    so, ro = fb.get(trade_dyn, 'sendRes', 'object'), fb.get(trade_dyn, 'receiveRes', 'object')
    fb.op('JNull', reg=so, offset=no)
    fb.op('JNull', reg=ro, offset=no)
    fb.op('JNotEq', a=so, b=fb.dyn(expect_send), offset=no)
    fb.op('JNotEq', a=ro, b=fb.dyn(expect_recv), offset=no)
    for side in ('sendRes', 'receiveRes'):
        for fld in ('treaties', 'agents'):
            sk, ln = _uid('tmz'), fb.get(trade_dyn, side, fld, 'length')
            fb.op('JNull', reg=ln, offset=sk)
            fb.op('SafeCast', dst=k, src=ln)
            fb.op('JSGt', a=k, b=zi, offset=no)
            fb.label(sk)
    _side_matches(fb, b, cx, trade_dyn, 'sendRes', s_r1, s_q1, s_r2, s_q2, no)
    _side_matches(fb, b, cx, trade_dyn, 'receiveRes', r_r1, r_q1, r_r2, r_q2, no)


def _check_tradable_and_stock(fb, b, cx, fac, peer, st, gv1, gq1, gv2, gq2, av, why_reg, bad, own_rsv_subtract=False):
    """Check live tradability in both directions and actual stock minus active reservations."""
    zi = b.const('i32', 0)
    fb.op('Mov', dst=why_reg, src=fb.string('tradable'))
    _listed_res(fb, b, cx, fac, peer, gv1, bad)
    _listed_res(fb, b, cx, peer, fac, av, bad)
    ng2_t, ng2_s = _uid('ct2'), _uid('cs2')
    fb.op('JEq', a=_str_cmp(fb, b, gv2, '-'), b=zi, offset=ng2_t)
    _listed_res(fb, b, cx, fac, peer, gv2, bad)
    fb.label(ng2_t)
    fb.op('Mov', dst=why_reg, src=fb.string('stock'))
    for gv, gq, skip_l in ((gv1, gq1, None), (gv2, gq2, ng2_s)):
        if skip_l is not None:
            fb.op('JEq', a=_str_cmp(fb, b, gv, '-'), b=zi, offset=skip_l)
        idx, avail, qf = _i(fb, cx), _f(fb, cx), _f(fb, cx)
        _res_idx_of(fb, b, cx, gv, idx, bad)
        _avail_stock(fb, b, cx, fac, st, gv, idx, avail)
        fb.op('ToSFloat', dst=qf, src=gq)
        if own_rsv_subtract:
            fb.op('Add', dst=avail, a=avail, b=qf)
        fb.op('JSLt', a=avail, b=qf, offset=bad)
        if skip_l is not None:
            fb.label(skip_l)


def _check_start_trade(fb, b, cx, fac, peer, dir_s, succ, pend, why_reg, bad):
    """When `dir_s == 'send'`, run read-only `TradeManager.checkStartTrade(tm, peer)`; map failure to `pending`/`engine`."""
    ok = _uid('cso')
    fb.op('JNotEq', a=_str_cmp(fb, b, dir_s, 'send'), b=b.const('i32', 0), offset=ok)
    tm = b.field(fac, 'tradeManager')
    fb.op('Mov', dst=why_reg, src=fb.string('engine'))
    fb.op('JNull', reg=tm, offset=bad)
    po = fb.reg(cx.t('ent.Object'))
    fb.op('Mov', dst=po, src=peer)
    ri = _i(fb, cx)
    fb.op('EnumIndex', dst=ri, value=b.call('logic.TradeManager.checkStartTrade', tm, po))
    fb.op('JEq', a=ri, b=b.const('i32', succ), offset=ok)
    fb.op('JNotEq', a=ri, b=b.const('i32', pend), offset=bad)
    fb.op('Mov', dst=why_reg, src=fb.string('pending'))
    fb.op('JAlways', offset=bad)
    fb.label(ok)


def _store_auth(fb, b, cx, actor, peer, dir_lit, tref_dyn, did, pol, gv1, gq1, gv2, gq2, av, aq, dl):
    """Install one-shot exact final-veto auth in `TR_AUTH[actor][peer]` and return the pair map."""
    auth = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=auth)
    _puts(b, auth, (('actor', actor), ('peer', peer), ('dir', fb.string(dir_lit)), ('tref', tref_dyn),
                    ('did', did), ('pol', pol), ('gv1', gv1), ('gq1', gq1), ('gv2', gv2), ('gq2', gq2),
                    ('av', av), ('aq', aq), ('dl', dl), ('used', b.const('i32', 0))))
    am = _pair_map(fb, b, cx, TR_AUTH, actor)
    b.call('haxe.ds.ObjectMap.set', am, fb.dyn(peer), fb.dyn(auth))
    return am


def _unpack_rec(fb, cx, obj):
    """Read common trade command fields from `obj` into fresh typed registers."""
    did, rev, pol, gq1, gq2, aq = (_i(fb, cx) for _ in range(6))
    qid, peer_s, gv1, gv2, av = (fb.reg(cx.t('String')) for _ in range(5))
    _gets(fb, cx, obj, (('did', did), ('rev', rev), ('pol', pol), ('qid', qid), ('peerKind', peer_s),
                        ('gv1', gv1), ('gq1i', gq1), ('gv2', gv2), ('gq2i', gq2), ('av', av), ('aqi', aq)))
    return did, rev, pol, qid, peer_s, gv1, gq1, gv2, gq2, av, aq


def _cmd_shell(cx):
    """Build FB/B and pre-initialize all common `quoteTrade`/`commitTrade` registers before `try_()`."""
    names = _reasons(cx)
    succ, pend = names.index('Success'), names.index('AlreadyPendingTrade')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('logic.state.State'), cx.t('dyn'), cx.t('dyn')], cx.t('String'))
    b = B(fb)
    zi = b.const('i32', 0)
    res = fb.reg(cx.t('String'))
    fb.op('Mov', dst=res, src=fb.string('error'))
    ints = tuple(_i(fb, cx) for _ in range(7))  # did, rev, pol, edid, gq1, gq2, aq
    for r_ in ints:
        fb.op('Mov', dst=r_, src=zi)
    strs = tuple(fb.reg(cx.t('String')) for _ in range(7))  # peer_s, dir_s, gv1, gv2, av, qid, warn
    for r_ in strs[:-1]:
        fb.op('Mov', dst=r_, src=fb.string('-'))
    fb.op('Mov', dst=strs[-1], src=fb.string('none'))
    dl_f, ot_nul = _f(fb, cx), _nul(fb, cx.t('dyn'))
    fb.op('Mov', dst=dl_f, src=b.const('f64', 0))
    return fb, b, succ, pend, zi, res, ints, strs, dl_f, ot_nul


def build_quote_trade_cmd(cx, helpers, stance, gap, new_ids):
    """aimod_cmd_quote_trade(fac, st, u, rec) -> String: read-only exact `quoteTrade` command (gcap.cmd bit 2)."""
    fb, b, succ, pend, zi, res, (did, rev, pol, edid, gq1, gq2, aq), (peer_s, dir_s, gv1, gv2, av, qid, warn), dl_f, ot_nul = _cmd_shell(cx)
    guard = fb.try_()
    for k_, dst_ in (('decisionId', did), ('revision', rev), ('policyRev', pol)):
        fb.op('SafeCast', dst=dst_, src=fb.get(2, k_))
    act = fb.get(2, 'action')
    fb.op('Mov', dst=res, src=fb.string('field'))
    _only_fields(fb, b, cx, act, QUOTE_ACTION_KEYS, 'rej')
    _parse_trade_terms(fb, b, cx, act, peer_s, dir_s, gv1, gq1, gv2, gq2, av, aq, res, 'rej')
    tfp = _terms_fp(fb, b, cx, peer_s, dir_s, gv1, gq1, gv2, gq2, av, aq)
    did_map, did_key = _check_did_dup(fb, b, cx, 0, did, 3, 'quoteTrade', tfp, res, edid, 'live_chk', 'rej_val', 'end')
    fb.label('live_chk')
    peer = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=res, src=fb.string('target'))
    _find_peer(fb, b, cx, 1, 0, peer_s, peer, 'blk')
    _check_tradable_and_stock(fb, b, cx, 0, peer, 1, gv1, gq1, gv2, gq2, av, res, 'blk', own_rsv_subtract=False)
    _check_start_trade(fb, b, cx, 0, peer, dir_s, succ, pend, res, 'blk')
    _compute_warn(fb, b, cx, 1, 0, peer, stance, gap, gv1, gq1, gv2, gq2, warn)
    fb.op('Mov', dst=qid, src=b.call('$String.__add__', fb.string('q'), did_key))
    fb.op('Add', dst=dl_f, a=b.field(1, 'time'), b=b.const('f64', TR_QUOTE_TTL))
    qobj, drec = fb.reg(cx.t('dynobj')), fb.reg(cx.t('dynobj'))
    fb.op('New', dst=qobj)
    q1f, q2f, aqf = _f(fb, cx), _f(fb, cx), _f(fb, cx)
    for dst_, src_ in ((q1f, gq1), (q2f, gq2), (aqf, aq)):
        fb.op('ToSFloat', dst=dst_, src=src_)
    _puts(b, qobj, (('qid', qid), ('did', did), ('rev', rev), ('pol', pol), ('peer', peer), ('peerKind', peer_s),
                    ('dir', dir_s), ('gv1', gv1), ('gq1', q1f), ('gq1i', gq1), ('gv2', gv2), ('gq2', q2f),
                    ('gq2i', gq2), ('av', av), ('aq', aqf), ('aqi', aq), ('fp', tfp), ('exp', dl_f), ('warn', warn),
                    ('used', zi), ('by_did', zi)))
    b.call('haxe.ds.StringMap.set', _str_map(fb, b, cx, TR_QUOTES, 0), qid, fb.dyn(qobj))
    fb.op('New', dst=drec)
    _puts(b, drec, (('did', did), ('kind', fb.string('quoteTrade')), ('tfp', tfp), ('st', fb.string('quoted')),
                    ('qid', qid)))
    b.call('haxe.ds.StringMap.set', did_map, did_key, fb.dyn(drec))
    _log_gcmd(fb, b, cx, helpers, 0, did, rev, pol, 'quoteTrade', 'quoted', 'ok', zi, qid, peer_s, dir_s,
              gv1, gq1, gv2, gq2, av, aq, fb.dyn(dl_f), warn, zi, ot_nul)
    fb.op('Null', dst=res)
    fb.op('JAlways', offset='end')
    for lbl, stg, p_k, d_k, g1_, q1_, g2_, q2_, a_, aq_, w_ in (
        ('blk', 'blocked', peer_s, dir_s, gv1, gq1, gv2, gq2, av, aq, warn),
        ('rej', 'rejected', '-', '-', '-', zi, '-', zi, '-', zi, 'none'),
        ('rej_val', 'rejected', peer_s, dir_s, gv1, gq1, gv2, gq2, av, aq, 'none'),
    ):
        fb.label(lbl)
        _log_gcmd(fb, b, cx, helpers, 0, did, rev, pol, 'quoteTrade', stg, res, edid, '-', p_k, d_k,
                  g1_, q1_, g2_, q2_, a_, aq_, fb.dyn(dl_f), w_, zi, ot_nul)
        fb.op('JAlways', offset='end')
    fb.label('end')
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=res)
    fid = fb.build()
    new_ids.add(fid)
    return fid


def build_commit_trade_cmd(cx, helpers, stance, gap, new_ids):
    """aimod_cmd_commit_trade(fac, st, u, rec) -> String: firm 1-turn `commitTrade` command (gcap.cmd bit 4)."""
    fb, b, succ, pend, zi, res, (did, rev, pol, edid, gq1, gq2, aq), (peer_s, dir_s, gv1, gv2, av, qid, warn), dl_f, ot_nul = _cmd_shell(cx)
    one, t, has_q, qobj = b.const('i32', 1), _f(fb, cx), fb.reg(cx.t('bool')), _nul(fb, cx.t('dyn'))
    fb.op('Mov', dst=t, src=b.const('f64', 0))
    fb.op('Bool', dst=has_q, value=False)
    guard = fb.try_()
    fb.op('Mov', dst=t, src=b.field(1, 'time'))
    for k_, dst_ in (('decisionId', did), ('revision', rev), ('policyRev', pol), ('expiresGameS', dl_f)):
        fb.op('SafeCast', dst=dst_, src=fb.get(2, k_))
    act = fb.get(2, 'action')
    fb.op('Mov', dst=res, src=fb.string('field'))
    _only_fields(fb, b, cx, act, COMMIT_ACTION_KEYS, 'rej')
    mxv = fb.get(act, 'maxAttempts')
    fb.op('JNull', reg=mxv, offset='mx_ok')
    fb.op('Mov', dst=res, src=fb.string('attempts'))
    mxi = _i(fb, cx)
    _int_field(fb, b, cx, act, 'maxAttempts', mxi, 'rej')
    fb.op('JNotEq', a=mxi, b=one, offset='rej')
    fb.label('mx_ok')
    qv = fb.get(act, 'quoteId')
    fb.op('JNull', reg=qv, offset='direct_path')
    fb.op('Mov', dst=res, src=fb.string('quote'))
    _nonempty_str(fb, b, cx, qv, qid, 'rej')
    fb.op('Bool', dst=has_q, value=True)
    _check_style_treaties(fb, b, cx, act, res, 'rej')
    fb.op('Mov', dst=qobj, src=b.call('haxe.ds.StringMap.get', _str_map(fb, b, cx, TR_QUOTES, 0), qid))
    fb.op('Mov', dst=res, src=fb.string('quote'))
    fb.op('JNull', reg=qobj, offset='rej')
    _gets(fb, cx, qobj, (('peerKind', peer_s), ('dir', dir_s), ('gv1', gv1), ('gq1i', gq1),
                         ('gv2', gv2), ('gq2i', gq2), ('av', av), ('aqi', aq)))
    for opt_k in ('peer', 'to', 'direction', 'give', 'ask'):
        fb.op('JNotNull', reg=fb.get(act, opt_k), offset='q_verify_opt')
    fb.op('JAlways', offset='terms_ready')
    fb.label('q_verify_opt')
    op_s, od_s, og1, og2, oav = (fb.reg(cx.t('String')) for _ in range(5))
    oq1, oq2, oaq = _i(fb, cx), _i(fb, cx), _i(fb, cx)
    fb.op('Mov', dst=res, src=fb.string('terms_mismatch'))
    for fk in ('peer', 'to'):
        nx, fv = _uid('qop'), fb.get(act, fk)
        fb.op('JNull', reg=fv, offset=nx)
        _nonempty_str(fb, b, cx, fv, op_s, 'rej_val')
        fb.op('JNotEq', a=_str_cmp(fb, b, op_s, peer_s), b=zi, offset='rej_val')
        fb.label(nx)
    dv2 = fb.get(act, 'direction')
    fb.op('JNull', reg=dv2, offset='qo_give')
    _parse_dir(fb, b, cx, dv2, od_s, res, 'rej_val')
    fb.op('Mov', dst=res, src=fb.string('terms_mismatch'))
    fb.op('JNotEq', a=_str_cmp(fb, b, od_s, dir_s), b=zi, offset='rej_val')
    fb.label('qo_give')
    gv_raw = fb.get(act, 'give')
    fb.op('JNull', reg=gv_raw, offset='qo_ask')
    _parse_give_array(fb, b, cx, gv_raw, og1, oq1, og2, oq2, res, 'rej_val')
    fb.op('Mov', dst=res, src=fb.string('terms_mismatch'))
    for a_, b_ in ((og1, gv1), (og2, gv2)):
        fb.op('JNotEq', a=_str_cmp(fb, b, a_, b_), b=zi, offset='rej_val')
    for a_, b_ in ((oq1, gq1), (oq2, gq2)):
        fb.op('JNotEq', a=a_, b=b_, offset='rej_val')
    fb.label('qo_ask')
    av_raw = fb.get(act, 'ask')
    fb.op('JNull', reg=av_raw, offset='terms_ready')
    _parse_ask_array(fb, b, cx, av_raw, oav, oaq, res, 'rej_val')
    fb.op('Mov', dst=res, src=fb.string('terms_mismatch'))
    fb.op('JNotEq', a=_str_cmp(fb, b, oav, av), b=zi, offset='rej_val')
    fb.op('JNotEq', a=oaq, b=aq, offset='rej_val')
    fb.op('JAlways', offset='terms_ready')
    fb.label('direct_path')
    _parse_trade_terms(fb, b, cx, act, peer_s, dir_s, gv1, gq1, gv2, gq2, av, aq, res, 'rej')
    fb.label('terms_ready')
    tfp = _terms_fp(fb, b, cx, peer_s, dir_s, gv1, gq1, gv2, gq2, av, aq)
    did_map, did_key = _check_did_dup(fb, b, cx, 0, did, 3, 'commitTrade', tfp, res, edid, 'live_chk', 'rej_val', 'end')
    fb.label('live_chk')
    fb.op('JFalse', cond=has_q, offset='q_chk_done')
    q_used, qexp2 = _i(fb, cx), _f(fb, cx)
    _gets(fb, cx, qobj, (('used', q_used), ('exp', qexp2)))
    fb.op('JEq', a=q_used, b=zi, offset='q_not_used')
    fb.op('DynGet', dst=edid, obj=qobj, field=cx.s('by_did'))
    fb.op('Mov', dst=res, src=fb.string('conflict'))
    fb.op('JAlways', offset='rej_val')
    fb.label('q_not_used')
    fb.op('JSLte', a=t, b=qexp2, offset='q_chk_done')
    b.call('haxe.ds.StringMap.remove', _str_map(fb, b, cx, TR_QUOTES, 0), qid)
    fb.op('Mov', dst=res, src=fb.string('quote_expired'))
    fb.op('JAlways', offset='exp_val')
    fb.label('q_chk_done')
    peer = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=res, src=fb.string('target'))
    _find_peer(fb, b, cx, 1, 0, peer_s, peer, 'blk')
    fb.op('JNotEq', a=_str_cmp(fb, b, dir_s, 'send'), b=zi, offset='chk_pre_conf')
    s_ex = b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, TR_SEND, 0), fb.dyn(peer))
    fb.op('JNull', reg=s_ex, offset='chk_rcpt_conf')
    fb.op('DynGet', dst=edid, obj=s_ex, field=cx.s('did'))
    fb.op('Mov', dst=res, src=fb.string('conflict'))
    fb.op('JAlways', offset='rej_val')
    fb.label('chk_rcpt_conf')
    r_ex = b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, TR_RCPT, 0), fb.dyn(peer))
    fb.op('JNull', reg=r_ex, offset='chk_leg')
    r_edid, r_rep = _i(fb, cx), _i(fb, cx)
    _gets(fb, cx, r_ex, (('did', r_edid), ('reported', r_rep)))
    fb.op('JEq', a=r_edid, b=zi, offset='chk_leg')
    fb.op('JNotEq', a=r_rep, b=zi, offset='chk_leg')
    fb.op('Mov', dst=edid, src=r_edid)
    fb.op('Mov', dst=res, src=fb.string('conflict'))
    fb.op('JAlways', offset='rej_val')
    fb.label('chk_pre_conf')
    pmap = _pair_map(fb, b, cx, TR_PRE, 0)
    p_ex = b.call('haxe.ds.ObjectMap.get', pmap, fb.dyn(peer))
    fb.op('JNull', reg=p_ex, offset='chk_leg')
    p_dl = _f(fb, cx)
    fb.op('DynGet', dst=p_dl, obj=p_ex, field=cx.s('dl'))
    fb.op('JSLte', a=t, b=p_dl, offset='pre_conf_hit')
    _release_rsv(fb, b, cx, 0, p_ex)
    b.call('haxe.ds.ObjectMap.remove', pmap, fb.dyn(peer))
    fb.op('JAlways', offset='chk_leg')
    fb.label('pre_conf_hit')
    fb.op('DynGet', dst=edid, obj=p_ex, field=cx.s('did'))
    fb.op('Mov', dst=res, src=fb.string('conflict'))
    fb.op('JAlways', offset='rej_val')
    fb.label('chk_leg')
    _check_tradable_and_stock(fb, b, cx, 0, peer, 1, gv1, gq1, gv2, gq2, av, res, 'blk', own_rsv_subtract=False)
    _check_start_trade(fb, b, cx, 0, peer, dir_s, succ, pend, res, 'blk')
    _compute_warn(fb, b, cx, 1, 0, peer, stance, gap, gv1, gq1, gv2, gq2, warn)
    fb.op('JFalse', cond=has_q, offset='q_cons_done')
    _puts(b, qobj, (('used', one), ('by_did', did)))
    fb.label('q_cons_done')
    q1f, q2f, aqf = _f(fb, cx), _f(fb, cx), _f(fb, cx)
    for dst_, src_ in ((q1f, gq1), (q2f, gq2), (aqf, aq)):
        fb.op('ToSFloat', dst=dst_, src=src_)
    _resv_add(fb, b, cx, 0, gv1, q1f)
    fb.op('JEq', a=_str_cmp(fb, b, gv2, '-'), b=zi, offset='rsv_done')
    _resv_add(fb, b, cx, 0, gv2, q2f)
    fb.label('rsv_done')
    cobj, drec = fb.reg(cx.t('dynobj')), fb.reg(cx.t('dynobj'))
    fb.op('New', dst=cobj)
    _puts(b, cobj, (('did', did), ('rev', rev), ('pol', pol), ('qid', qid), ('peer', peer), ('peerKind', peer_s),
                    ('dir', dir_s), ('gv1', gv1), ('gq1', q1f), ('gq1i', gq1), ('gv2', gv2), ('gq2', q2f),
                    ('gq2i', gq2), ('av', av), ('aq', aqf), ('aqi', aq), ('fp', tfp), ('dl', dl_f),
                    ('warn', warn), ('rsv', one), ('used', zi)))
    fb.op('JNotEq', a=_str_cmp(fb, b, dir_s, 'send'), b=zi, offset='store_pre')
    b.call('haxe.ds.ObjectMap.set', _pair_map(fb, b, cx, TR_SEND, 0), fb.dyn(peer), fb.dyn(cobj))
    fb.op('JAlways', offset='store_did')
    fb.label('store_pre')
    b.call('haxe.ds.ObjectMap.set', _pair_map(fb, b, cx, TR_PRE, 0), fb.dyn(peer), fb.dyn(cobj))
    fb.label('store_did')
    fb.op('New', dst=drec)
    _puts(b, drec, (('did', did), ('kind', fb.string('commitTrade')), ('tfp', tfp), ('st', fb.string('admitted')),
                    ('qid', qid)))
    b.call('haxe.ds.StringMap.set', did_map, did_key, fb.dyn(drec))
    _log_gcmd(fb, b, cx, helpers, 0, did, rev, pol, 'commitTrade', 'admitted', 'ok', zi, qid, peer_s, dir_s,
              gv1, gq1, gv2, gq2, av, aq, fb.dyn(dl_f), warn, zi, ot_nul)
    fb.op('Null', dst=res)
    fb.op('JAlways', offset='end')
    for lbl, stg, p_k, d_k, g1_, q1_, g2_, q2_, a_, aq_, w_ in (
        ('blk', 'blocked', peer_s, dir_s, gv1, gq1, gv2, gq2, av, aq, warn),
        ('exp_val', 'expired', peer_s, dir_s, gv1, gq1, gv2, gq2, av, aq, 'none'),
        ('rej', 'rejected', '-', '-', '-', zi, '-', zi, '-', zi, 'none'),
        ('rej_val', 'rejected', peer_s, dir_s, gv1, gq1, gv2, gq2, av, aq, 'none'),
    ):
        fb.label(lbl)
        _log_gcmd(fb, b, cx, helpers, 0, did, rev, pol, 'commitTrade', stg, res, edid, qid, p_k, d_k,
                  g1_, q1_, g2_, q2_, a_, aq_, fb.dyn(dl_f), w_, zi, ot_nul)
        fb.op('JAlways', offset='end')
    fb.label('end')
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=res)
    fid = fb.build()
    new_ids.add(fid)
    return fid


def _update_did_stage(fb, b, cx, fac, did_i32, new_stage):
    """Update `TR_DID[fac][Std.string(did)].st = new_stage` if the decision record exists."""
    skip = _uid('uds')
    dm = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, TR_DID), fb.dyn(fac))
    fb.op('JNull', reg=dm, offset=skip)
    dr = b.call('haxe.ds.StringMap.get', b.cast(dm, 'haxe.ds.StringMap'), b.call('$Std.string', fb.dyn(did_i32)))
    fb.op('JNull', reg=dr, offset=skip)
    b.put(dr, 'st', fb.string(new_stage) if isinstance(new_stage, str) else new_stage)
    fb.label(skip)


def _pair_iter(fb, b, cx, map_name, fac, facs, nf, i, lp_lbl, skip_lbl):
    """Begin a loop over peers `x` with non-null entries in pair map `map_name[fac]`; returns `(pm, x, entry)`."""
    raw = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, map_name), fb.dyn(fac))
    fb.op('JNull', reg=raw, offset=skip_lbl)
    pm = b.cast(raw, 'haxe.ds.ObjectMap')
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(lp_lbl)
    fb.op('JSGte', a=i, b=nf, offset=skip_lbl)
    x = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset=lp_lbl)
    ent = b.call('haxe.ds.ObjectMap.get', pm, fb.dyn(x))
    fb.op('JNull', reg=ent, offset=lp_lbl)
    return pm, x, ent


def build_trade_cmd_tick(cx, helpers, gap, execf, new_ids):
    """aimod_tcmd(mil, dt): runs BEFORE `aimod_treq`, `aimod_ttick`, `aimod_tgood`, `pdec`.
    A. Reconciles directed-pair settlement receipts (`TR_RCPT`). B. Expires stale preapprovals (`TR_PRE`).
    C. Executes queued delegated sends (`TR_SEND`) via `aimod_texec`."""
    from rules.trade import C_BAD, C_BUSY, C_DRAFT, C_ITEMS, C_NODRAFT, C_TRADABLE, C_UNLOCK, C_WEIGHT
    names = _reasons(cx)
    succ, pend = names.index('Success'), names.index('AlreadyPendingTrade')
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void, zi, one, zero, ot_nul = fb.reg(cx.t('void')), b.const('i32', 0), b.const('i32', 1), b.const('f64', 0), _nul(fb, cx.t('dyn'))
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    t, tm = b.field(st, 'time'), b.field(fac, 'tradeManager')
    fb.op('JNull', reg=tm, offset='end')
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='end')
    nf, i = b.field(facs, 'length'), _i(fb, cx)

    def emit_term_rcpt(rcpt_obj, rm_obj, peer_x, did_r, rev_r, pol_r, qid_r, pk_r, g1_r, q1_r, g2_r, q2_r,
                       av_r, aq_r, att_r, st_r, ot_r):
        b.put(rcpt_obj, 'reported', one)
        _update_did_stage(fb, b, cx, fac, did_r, st_r)
        why_r, lg = fb.reg(cx.t('String')), _uid('rgl')
        fb.op('Mov', dst=why_r, src=st_r)
        fb.op('JNotEq', a=_str_cmp(fb, b, st_r, 'settled'), b=zi, offset=lg)
        fb.op('Mov', dst=why_r, src=fb.string('ok'))
        fb.label(lg)
        _log_gcmd(fb, b, cx, helpers, fac, did_r, rev_r, pol_r, 'commitTrade', st_r, why_r, zi, qid_r, pk_r, 'send',
                  g1_r, q1_r, g2_r, q2_r, av_r, aq_r, fb.dyn(zero), 'none', att_r, ot_r)
        b.call('haxe.ds.ObjectMap.remove', rm_obj, fb.dyn(peer_x))

    # Step A: Reconcile directed-pair pending settlement receipts (TR_RCPT[fac])
    rm, x, rcpt = _pair_iter(fb, b, cx, TR_RCPT, fac, facs, nf, i, 'ra_lp', 'step_b')
    rep, rdid, rst = _i(fb, cx), _i(fb, cx), fb.reg(cx.t('String'))
    _gets(fb, cx, rcpt, (('reported', rep), ('did', rdid), ('st', rst)))
    fb.op('JNotEq', a=rep, b=zi, offset='ra_lp')
    fb.op('JEq', a=rdid, b=zi, offset='ra_lp')
    fb.op('JNotEq', a=_str_cmp(fb, b, rst, 'pending'), b=zi, offset='ra_term')
    xo0, chk0 = fb.reg(cx.t('ent.Object')), _i(fb, cx)
    fb.op('Mov', dst=xo0, src=x)
    fb.op('EnumIndex', dst=chk0, value=b.call('logic.TradeManager.checkStartTrade', tm, xo0))
    fb.op('JEq', a=chk0, b=b.const('i32', pend), offset='ra_lp')
    fb.op('Mov', dst=rst, src=fb.string('unknown'))
    b.put(rcpt, 'st', rst)
    fb.label('ra_term')
    fb.op('JEq', a=_str_cmp(fb, b, rst, 'sending'), b=zi, offset='ra_lp')
    _, rrev, rpol, rqid, rpeer, rgv1, rgq1, rgv2, rgq2, rav, raq = _unpack_rec(fb, cx, rcpt)
    ratt = _i(fb, cx)
    fb.op('DynGet', dst=ratt, obj=rcpt, field=cx.s('att'))
    emit_term_rcpt(rcpt, rm, x, rdid, rrev, rpol, rqid, rpeer, rgv1, rgq1, rgv2, rgq2, rav, raq, ratt, rst, fb.get(rcpt, 'ot'))
    fb.op('JAlways', offset='ra_lp')

    # Step B: Prune expired incoming preapprovals (TR_PRE[fac]) and release reservations
    fb.label('step_b')
    pm, x, pre = _pair_iter(fb, b, cx, TR_PRE, fac, facs, nf, i, 'rb_lp', 'step_c')
    pdl = _f(fb, cx)
    fb.op('DynGet', dst=pdl, obj=pre, field=cx.s('dl'))
    fb.op('JSLte', a=t, b=pdl, offset='rb_lp')
    _release_rsv(fb, b, cx, fac, pre)
    b.call('haxe.ds.ObjectMap.remove', pm, fb.dyn(x))
    pdid, prev, ppol, pqid, ppeer, pgv1, pgq1, pgv2, pgq2, pav, paq = _unpack_rec(fb, cx, pre)
    _update_did_stage(fb, b, cx, fac, pdid, 'expired')
    _log_gcmd(fb, b, cx, helpers, fac, pdid, prev, ppol, 'commitTrade', 'expired', 'deadline', zi, pqid, ppeer,
              'receive', pgv1, pgq1, pgv2, pgq2, pav, paq, fb.dyn(pdl), 'none', zi, ot_nul)
    fb.op('JAlways', offset='rb_lp')

    # Step C: Service queued delegated sends (TR_SEND[fac]) BEFORE autonomous trade/pdec initiation
    fb.label('step_c')
    sm, x, cmd = _pair_iter(fb, b, cx, TR_SEND, fac, facs, nf, i, 'rc_lp', 'end')
    cdid, crev, cpol, cqid, cpeer, cgv1, cgq1, cgv2, cgq2, cav, caq = _unpack_rec(fb, cx, cmd)
    cgq1f, cgq2f, caqf, cdl, cwarn = _f(fb, cx), _f(fb, cx), _f(fb, cx), _f(fb, cx), fb.reg(cx.t('String'))
    _gets(fb, cx, cmd, (('gq1', cgq1f), ('gq2', cgq2f), ('aq', caqf), ('dl', cdl), ('warn', cwarn)))
    cwhy = fb.reg(cx.t('String'))
    fb.op('Mov', dst=cwhy, src=fb.string('deadline'))
    fb.op('JSLte', a=t, b=cdl, offset='rc_alive')
    _release_rsv(fb, b, cx, fac, cmd)
    b.call('haxe.ds.ObjectMap.remove', sm, fb.dyn(x))
    _update_did_stage(fb, b, cx, fac, cdid, 'expired')
    _log_gcmd(fb, b, cx, helpers, fac, cdid, crev, cpol, 'commitTrade', 'expired', 'deadline', zi, cqid, cpeer,
              'send', cgv1, cgq1, cgv2, cgq2, cav, caq, fb.dyn(cdl), cwarn, zi, ot_nul)
    fb.op('JAlways', offset='rc_lp')
    fb.label('rc_alive')
    fb.op('Mov', dst=cwhy, src=fb.string('target'))
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', x), offset='rc_blk')
    _check_tradable_and_stock(fb, b, cx, fac, x, st, cgv1, cgq1, cgv2, cgq2, cav, cwhy, 'rc_blk', own_rsv_subtract=True)
    _check_start_trade(fb, b, cx, fac, x, fb.string('send'), succ, pend, cwhy, 'rc_blk')
    att, ctx = _next_att(fb, b, cx, fac), fb.reg(cx.t('dynobj'))
    fb.op('New', dst=ctx)
    _puts(b, ctx, (('att', att), ('did', cdid), ('rev', crev), ('pol', cpol), ('qid', cqid), ('peer', x),
                   ('peerKind', cpeer), ('gv1', cgv1), ('gq1', cgq1f), ('gq1i', cgq1), ('gv2', cgv2),
                   ('gq2', cgq2f), ('gq2i', cgq2), ('av', cav), ('aq', caqf), ('aqi', caq), ('dl', cdl)))
    ctxm = _global_map(fb, b, cx, TR_SEND_CTX)
    b.call('haxe.ds.ObjectMap.set', ctxm, fb.dyn(fac), fb.dyn(ctx))
    gv2_arg, askrow = _nul(fb, cx.t('String')), _i(fb, cx)
    fb.op('JEq', a=_str_cmp(fb, b, cgv2, '-'), b=zi, offset='rc_g2n')
    fb.op('Mov', dst=gv2_arg, src=cgv2)
    fb.label('rc_g2n')
    fb.op('Mov', dst=askrow, src=zi)
    _res_idx_of(fb, b, cx, cav, askrow, 'rc_ar0')
    fb.label('rc_ar0')
    code = _i(fb, cx)
    fb.op('Mov', dst=code, src=b.const('i32', C_BAD))
    gex = fb.try_()
    fb.op('CallN', dst=code, fun=execf, args=[fac, x, cgv1, cgq1f, cav, caqf, _nul(fb, cx.t('String')), zero,
                                              askrow, gv2_arg, cgq2f])
    fb.end_try(gex)
    b.call('haxe.ds.ObjectMap.remove', ctxm, fb.dyn(fac))
    _release_rsv(fb, b, cx, fac, cmd)
    b.call('haxe.ds.ObjectMap.remove', sm, fb.dyn(x))
    fb.op('JNotEq', a=code, b=b.const('i32', succ), offset='rc_fail')
    rcpt2 = b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, TR_RCPT, fac), fb.dyn(x))
    ot2, st2 = _nul(fb, cx.t('dyn')), fb.reg(cx.t('String'))
    fb.op('Mov', dst=st2, src=fb.string('pending'))
    fb.op('JNull', reg=rcpt2, offset='rc_sent_log')
    fb.op('Mov', dst=ot2, src=fb.get(rcpt2, 'ot'))
    fb.op('DynGet', dst=st2, obj=rcpt2, field=cx.s('st'))
    fb.label('rc_sent_log')
    _update_did_stage(fb, b, cx, fac, cdid, 'sent')
    _log_gcmd(fb, b, cx, helpers, fac, cdid, crev, cpol, 'commitTrade', 'sent', 'ok', zi, cqid, cpeer, 'send',
              cgv1, cgq1, cgv2, cgq2, cav, caq, fb.dyn(cdl), cwarn, att, ot2)
    fb.op('JEq', a=_str_cmp(fb, b, st2, 'pending'), b=zi, offset='rc_lp')
    fb.op('JEq', a=_str_cmp(fb, b, st2, 'sending'), b=zi, offset='rc_lp')
    fb.op('JNull', reg=rcpt2, offset='rc_lp')
    emit_term_rcpt(rcpt2, _pair_map(fb, b, cx, TR_RCPT, fac), x, cdid, crev, cpol, cqid, cpeer, cgv1, cgq1,
                   cgv2, cgq2, cav, caq, att, st2, ot2)
    fb.op('JAlways', offset='rc_lp')
    fb.label('rc_fail')
    fstage, fwhy = fb.reg(cx.t('String')), fb.reg(cx.t('String'))
    fb.op('Mov', dst=fstage, src=fb.string('failed'))
    fb.op('Mov', dst=fwhy, src=fb.string('engine'))
    for c_, stg_, wh_ in ((C_BUSY, 'blocked', 'busy'), (C_DRAFT, 'blocked', 'draft'),
                          (C_TRADABLE, 'blocked', 'tradable'), (C_UNLOCK, 'blocked', 'unlock'),
                          (C_DRAFT_MISMATCH, 'failed', 'draft_mismatch'), (C_ITEMS, 'failed', 'items'),
                          (C_BAD, 'failed', 'terms'), (C_NODRAFT, 'failed', 'draft'), (C_WEIGHT, 'failed', 'weights')):
        nx = _uid('rcf')
        fb.op('JNotEq', a=code, b=b.const('i32', c_), offset=nx)
        fb.op('Mov', dst=fstage, src=fb.string(stg_))
        fb.op('Mov', dst=fwhy, src=fb.string(wh_))
        fb.label(nx)
    _update_did_stage(fb, b, cx, fac, cdid, fstage)
    _log_gcmd(fb, b, cx, helpers, fac, cdid, crev, cpol, 'commitTrade', fstage, fwhy, zi, cqid, cpeer, 'send',
              cgv1, cgq1, cgv2, cgq2, cav, caq, fb.dyn(cdl), cwarn, att, ot_nul)
    fb.op('JAlways', offset='rc_lp')
    fb.label('rc_blk')
    _release_rsv(fb, b, cx, fac, cmd)
    b.call('haxe.ds.ObjectMap.remove', sm, fb.dyn(x))
    _update_did_stage(fb, b, cx, fac, cdid, 'blocked')
    _log_gcmd(fb, b, cx, helpers, fac, cdid, crev, cpol, 'commitTrade', 'blocked', cwhy, zi, cqid, cpeer, 'send',
              cgv1, cgq1, cgv2, cgq2, cav, caq, fb.dyn(cdl), cwarn, zi, ot_nul)
    fb.op('JAlways', offset='rc_lp')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    new_ids.add(fid)
    return fid


def emit_texec_before_send(fb, b, cx, fac, x, trade, res_reg, rst_lbl):
    """Hook inside `trade.py` `build_trade_exec` RIGHT BEFORE `sendTrade`: validates delegated final draft item-for-item,
    stores directed-pair receipt BEFORE `sendTrade`, and installs one-shot exact `TR_AUTH[fac][x]`."""
    zi, one = b.const('i32', 0), b.const('i32', 1)
    auto_l, done_l, bad_l = _uid('tbs_a'), _uid('tbs_d'), _uid('tbs_b')
    ctx = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, TR_SEND_CTX), fb.dyn(fac))
    fb.op('JNull', reg=ctx, offset=auto_l)
    cpeer = fb.reg(cx.t('ent.Faction'))
    fb.op('DynGet', dst=cpeer, obj=ctx, field=cx.s('peer'))
    fb.op('JNotEq', a=cpeer, b=x, offset=bad_l)
    did, rev, pol, qid, pk, gv1, gq1i, gv2, gq2i, av, aqi = _unpack_rec(fb, cx, ctx)
    att, gq1, gq2, aq, dl = _i(fb, cx), _f(fb, cx), _f(fb, cx), _f(fb, cx), _f(fb, cx)
    _gets(fb, cx, ctx, (('att', att), ('gq1', gq1), ('gq2', gq2), ('aq', aq), ('dl', dl)))
    _trade_matches_terms(fb, b, cx, fb.dyn(trade), fac, x, gv1, gq1, gv2, gq2, av, aq, None, None, bad_l)
    rcpt = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=rcpt)
    _puts(b, rcpt, (('att', att), ('did', did), ('rev', rev), ('pol', pol), ('qid', qid), ('peerKind', pk),
                    ('gv1', gv1), ('gq1', gq1), ('gq1i', gq1i), ('gv2', gv2), ('gq2', gq2), ('gq2i', gq2i),
                    ('av', av), ('aq', aq), ('aqi', aqi), ('tref', fb.dyn(trade)), ('ot', _nul(fb, cx.t('dyn'))),
                    ('st', fb.string('sending')), ('ans', fb.string('none')), ('r', b.const('i32', -1)),
                    ('reported', zi), ('auto', zi)))
    b.call('haxe.ds.ObjectMap.set', _pair_map(fb, b, cx, TR_RCPT, fac), fb.dyn(x), fb.dyn(rcpt))
    _store_auth(fb, b, cx, fac, x, 'send', fb.dyn(trade), did, pol, gv1, gq1, gv2, gq2, av, aq, dl)
    fb.op('JAlways', offset=done_l)
    fb.label(bad_l)
    fb.op('Mov', dst=res_reg, src=b.const('i32', C_DRAFT_MISMATCH))
    fb.op('JAlways', offset=rst_lbl)
    fb.label(auto_l)
    arcpt = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=arcpt)
    _puts(b, arcpt, (('att', _next_att(fb, b, cx, fac)), ('did', zi), ('tref', fb.dyn(trade)),
                     ('ot', _nul(fb, cx.t('dyn'))), ('st', fb.string('sending')), ('ans', fb.string('none')),
                     ('r', b.const('i32', -1)), ('reported', zi), ('auto', one)))
    b.call('haxe.ds.ObjectMap.set', _pair_map(fb, b, cx, TR_RCPT, fac), fb.dyn(x), fb.dyn(arcpt))
    fb.label(done_l)


def emit_texec_after_send(fb, b, cx, fac, x, trade, ri, succ, skip_auto_lbl):
    """Hook inside `trade.py` `build_trade_exec` RIGHT AFTER `sendTrade`: clears `TR_AUTH[fac][x]`, updates
    `TR_RCPT[fac][x]` with full float `ot`, and skips autonomous `T_SETTLE` clobbering for delegated sends."""
    zi = b.const('i32', 0)
    am_raw, no_am = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, TR_AUTH), fb.dyn(fac)), _uid('tan')
    fb.op('JNull', reg=am_raw, offset=no_am)
    b.call('haxe.ds.ObjectMap.remove', b.cast(am_raw, 'haxe.ds.ObjectMap'), fb.dyn(x))
    fb.label(no_am)
    rm_raw = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, TR_RCPT), fb.dyn(fac))
    no_rm, fail_l, done_l, has_ot = _uid('trn'), _uid('trf'), _uid('trd'), _uid('tho')
    fb.op('JNull', reg=rm_raw, offset=no_rm)
    rm = b.cast(rm_raw, 'haxe.ds.ObjectMap')
    rcpt = b.call('haxe.ds.ObjectMap.get', rm, fb.dyn(x))
    fb.op('JNull', reg=rcpt, offset=no_rm)
    fb.op('JNotEq', a=ri, b=b.const('i32', succ), offset=fail_l)
    fb.op('JNotNull', reg=fb.get(rcpt, 'ot'), offset=has_ot)
    b.put(rcpt, 'ot', fb.get(trade, 'time'))
    fb.label(has_ot)
    cur_st = fb.reg(cx.t('String'))
    fb.op('DynGet', dst=cur_st, obj=rcpt, field=cx.s('st'))
    fb.op('JNotEq', a=_str_cmp(fb, b, cur_st, 'sending'), b=zi, offset=done_l)
    b.put(rcpt, 'st', fb.string('pending'))
    fb.op('JAlways', offset=done_l)
    fb.label(fail_l)
    b.call('haxe.ds.ObjectMap.remove', rm, fb.dyn(x))
    fb.label(done_l)
    fb.label(no_rm)
    fb.op('JNotEq', a=ri, b=b.const('i32', succ), offset=no_rm + '2')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, TR_SEND_CTX), fb.dyn(fac)),
          offset=skip_auto_lbl)
    fb.label(no_rm + '2')


def emit_trade_preapprove(fb, b, cx, helpers, fac, sender, trade, res_reg, done_reg, end_lbl):
    """Hook at the top of `trade.py` `build_trade_incoming` (BEFORE local valuation, treaty skip, and leader vetoes).
    Checks single-use exact reversed preapproval in `TR_PRE[fac][sender]`; declines tampered bundles (`terms_mismatch`)."""
    succ, zi = _reasons(cx).index('Success'), b.const('i32', 0)
    fall, exp_l, mis_l, fail_l = _uid('paf'), _uid('pae'), _uid('pam'), _uid('pax')
    pm_raw = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, TR_PRE), fb.dyn(fac))
    fb.op('JNull', reg=pm_raw, offset=fall)
    pm = b.cast(pm_raw, 'haxe.ds.ObjectMap')
    pre = b.call('haxe.ds.ObjectMap.get', pm, fb.dyn(sender))
    fb.op('JNull', reg=pre, offset=fall)
    t, pdl = b.field(_state(fb, b, cx), 'time'), _f(fb, cx)
    pgq1f, pgq2f, paqf = _f(fb, cx), _f(fb, cx), _f(fb, cx)
    pdid, prev, ppol, pqid, ppeer, pgv1, pgq1, pgv2, pgq2, pav, paq = _unpack_rec(fb, cx, pre)
    _gets(fb, cx, pre, (('dl', pdl), ('gq1', pgq1f), ('gq2', pgq2f), ('aq', paqf)))
    fb.op('JSGt', a=t, b=pdl, offset=exp_l)
    _release_rsv(fb, b, cx, fac, pre)
    b.call('haxe.ds.ObjectMap.remove', pm, fb.dyn(sender))
    b.put(pre, 'used', b.const('i32', 1))
    tm = b.field(fac, 'tradeManager')
    fb.op('JNull', reg=tm, offset=end_lbl)
    so, ot_d = fb.reg(cx.t('ent.Object')), fb.get(trade, 'time')
    fb.op('Mov', dst=so, src=sender)
    _trade_matches_terms(fb, b, cx, trade, sender, fac, pav, paqf, None, None, pgv1, pgq1f, pgv2, pgq2f, mis_l)
    am = _store_auth(fb, b, cx, fac, sender, 'receive', trade, pdid, ppol, pgv1, pgq1f, pgv2, pgq2f, pav, paqf, pdl)
    fb.op('Bool', dst=done_reg, value=True)
    gcf = fb.try_()
    fb.op('Mov', dst=res_reg, src=b.call('logic.TradeManager.confirmTrade', tm, so))
    fb.end_try(gcf)
    b.call('haxe.ds.ObjectMap.remove', am, fb.dyn(sender))
    def log_pre(stg, wh, ot_v):
        _update_did_stage(fb, b, cx, fac, pdid, stg)
        _log_gcmd(fb, b, cx, helpers, fac, pdid, prev, ppol, 'commitTrade', stg, wh, zi, pqid, ppeer, 'receive',
                  pgv1, pgq1, pgv2, pgq2, pav, paq, fb.dyn(pdl), 'none', zi, ot_v)

    ri = _i(fb, cx)
    fb.op('EnumIndex', dst=ri, value=res_reg)
    fb.op('JNotEq', a=ri, b=b.const('i32', succ), offset=fail_l)
    log_pre('settled', 'ok', ot_d)
    fb.op('JAlways', offset=end_lbl)
    fb.label(fail_l)
    log_pre('failed', 'engine', ot_d)
    fb.op('JAlways', offset=end_lbl)
    fb.label(mis_l)
    fb.op('Bool', dst=done_reg, value=True)
    fb.op('Mov', dst=res_reg, src=b.call('logic.TradeManager.refuseTrade', tm, so))
    log_pre('refused', 'terms_mismatch', ot_d)
    fb.op('JAlways', offset=end_lbl)
    fb.label(exp_l)
    _release_rsv(fb, b, cx, fac, pre)
    b.call('haxe.ds.ObjectMap.remove', pm, fb.dyn(sender))
    log_pre('expired', 'deadline', _nul(fb, cx.t('dyn')))
    fb.label(fall)


def _emit_dip_auth(fb, b, cx, actor, peer, trd_dyn, expect_dir, deny_reg):
    """Shared single-decision final-veto bypass check for `dipobs.build_dip_send` / `build_dip_answer`."""
    zi, done = b.const('i32', 0), _uid('dad')
    fb.op('JFalse', cond=deny_reg, offset=done)
    for r_ in (actor, peer, trd_dyn):
        fb.op('JNull', reg=r_, offset=done)
    am_raw = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, TR_AUTH), fb.dyn(actor))
    fb.op('JNull', reg=am_raw, offset=done)
    am = b.cast(am_raw, 'haxe.ds.ObjectMap')
    auth = b.call('haxe.ds.ObjectMap.get', am, fb.dyn(peer))
    fb.op('JNull', reg=auth, offset=done)
    used, adid, adl = _i(fb, cx), _i(fb, cx), _f(fb, cx)
    adir, aact, apeer = fb.reg(cx.t('String')), fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('ent.Faction'))
    gv1, gv2, av = fb.reg(cx.t('String')), fb.reg(cx.t('String')), fb.reg(cx.t('String'))
    gq1, gq2, aq = _f(fb, cx), _f(fb, cx), _f(fb, cx)
    _gets(fb, cx, auth, (('used', used), ('dir', adir), ('actor', aact), ('peer', apeer), ('did', adid), ('dl', adl),
                         ('gv1', gv1), ('gq1', gq1), ('gv2', gv2), ('gq2', gq2), ('av', av), ('aq', aq)))
    fb.op('JNotEq', a=used, b=zi, offset=done)
    fb.op('JNotEq', a=_str_cmp(fb, b, adir, expect_dir), b=zi, offset=done)
    fb.op('JNotEq', a=aact, b=actor, offset=done)
    fb.op('JNotEq', a=apeer, b=peer, offset=done)
    tref = fb.get(auth, 'tref')
    fb.op('JNull', reg=tref, offset=done)
    fb.op('JNotEq', a=tref, b=trd_dyn, offset=done)
    fb.op('JSLte', a=adid, b=zi, offset=done)
    fb.op('JSGt', a=b.field(_state(fb, b, cx), 'time'), b=adl, offset=done)
    if expect_dir == 'send':
        _trade_matches_terms(fb, b, cx, trd_dyn, actor, peer, gv1, gq1, gv2, gq2, av, aq, None, None, done)
    else:
        _trade_matches_terms(fb, b, cx, trd_dyn, peer, actor, av, aq, None, None, gv1, gq1, gv2, gq2, done)
    b.put(auth, 'used', b.const('i32', 1))
    b.call('haxe.ds.ObjectMap.remove', am, fb.dyn(peer))
    fb.op('Bool', dst=deny_reg, value=False)
    fb.label(done)


def emit_dip_send_auth(fb, b, cx, sf, rf, trade_reg, deny_reg):
    """Hook in `dipobs.build_dip_send`: clear `deny_reg` ONLY for a matching authorized delegated send."""
    _emit_dip_auth(fb, b, cx, sf, rf, fb.dyn(trade_reg), 'send', deny_reg)


def emit_dip_answer_auth(fb, b, cx, af, sf, trd_dyn, deny_reg):
    """Hook in `dipobs.build_dip_answer` (`confirm`): clear `deny_reg` ONLY for a matching preapproved receive."""
    _emit_dip_auth(fb, b, cx, af, sf, trd_dyn, 'receive', deny_reg)


def emit_dip_answer_rcpt(fb, b, cx, sf, af, trd_dyn, ot_dyn, row_act, why, ri, one, exp, skip_legacy_lbl):
    """Hook in `dipobs.build_dip_answer` `log()`: links confirm/refuse/expire/cancel to directed-pair receipt
    `TR_RCPT[sf][af]`, retaining full float `ot`, and skips legacy `T_ANS`/`T_ANSF` for delegated receipts."""
    zi, done, matched = b.const('i32', 0), _uid('drd'), _uid('drm')
    for r_ in (sf, af, trd_dyn):
        fb.op('JNull', reg=r_, offset=done)
    rm_raw = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, TR_RCPT), fb.dyn(sf))
    fb.op('JNull', reg=rm_raw, offset=done)
    rcpt = b.call('haxe.ds.ObjectMap.get', b.cast(rm_raw, 'haxe.ds.ObjectMap'), fb.dyn(af))
    fb.op('JNull', reg=rcpt, offset=done)
    fb.op('JEq', a=fb.get(rcpt, 'tref'), b=trd_dyn, offset=matched)
    rot = fb.get(rcpt, 'ot')
    fb.op('JNull', reg=rot, offset=done)
    fb.op('JNull', reg=ot_dyn, offset=done)
    f1, f2 = _f(fb, cx), _f(fb, cx)
    fb.op('SafeCast', dst=f1, src=rot)
    fb.op('SafeCast', dst=f2, src=ot_dyn)
    fb.op('JNotEq', a=f1, b=f2, offset=done)
    fb.label(matched)
    fb.op('JNotEq', a=ri, b=one, offset=done)
    if row_act == 'confirm':
        _puts(b, rcpt, (('st', fb.string('settled')), ('ans', fb.string('confirm'))))
    elif row_act == 'refuse':
        b.put(rcpt, 'ans', fb.string('refuse'))
        if why == 'orig':
            not_exp = _uid('drx')
            fb.op('JFalse', cond=exp, offset=not_exp)
            b.put(rcpt, 'st', fb.string('expired'))
            fb.op('JAlways', offset=not_exp + 'd')
            fb.label(not_exp)
            b.put(rcpt, 'st', fb.string('refused'))
            fb.label(not_exp + 'd')
        else:
            b.put(rcpt, 'st', fb.string('refused'))
    elif row_act == 'cancel':
        _puts(b, rcpt, (('st', fb.string('cancelled')), ('ans', fb.string('cancel'))))
    b.put(rcpt, 'r', ri)
    fb.op('JNull', reg=ot_dyn, offset=done + 'o')
    b.put(rcpt, 'ot', ot_dyn)
    fb.label(done + 'o')
    rdid = _i(fb, cx)
    fb.op('DynGet', dst=rdid, obj=rcpt, field=cx.s('did'))
    fb.op('JNotEq', a=rdid, b=zi, offset=skip_legacy_lbl)
    fb.label(done)


def build_trade_cmd(cx, helpers, stance, new_ids):
    """Register v4 `quoteTrade` and `commitTrade` command executors and return the `aimod_tcmd` chain entry."""
    gap, execf = helpers['tgap'], helpers['texec']
    helpers['cmd_quoteTrade'] = build_quote_trade_cmd(cx, helpers, stance, gap, new_ids)
    helpers['cmd_commitTrade'] = build_commit_trade_cmd(cx, helpers, stance, gap, new_ids)
    helpers['command_executors'] = (*helpers.get('command_executors', ()), 'quoteTrade', 'commitTrade')
    return build_trade_cmd_tick(cx, helpers, gap, execf, new_ids)
