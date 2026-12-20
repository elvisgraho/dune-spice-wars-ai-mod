"""Delegated peace commitments (`seekTruce`, `keepPeace`, `reviseDecision` v4 commands, docs/LLM-STEERING.md §4).

Durable game-owned directed-pair peace commitments kept separate from the one-shot v4 command slot:
- `PC_LIST` (`pcplgl`, ObjectMap: Faction -> ArrayObj of currently non-terminal commitment dynobjs for that faction).
- `PC_DID` (`pcplgd`, ObjectMap: Faction -> StringMap(Std.string(did) -> commitment dynobj), kept across terminal states
  for idempotent `dupcmd` retries and `reviseDecision` lookup).

Commitment record fields:
  did (i32), rev (i32), pol (i32), exrev (i32), kind (String: seekTruce | keepPeace | reviseDecision),
  peer (String: peer faction kind), pef (dyn: ent.Faction), scope (String: truce | no_war | revise),
  start (f64), by (f64), until (f64), maxInf (i32), sdown (i32: 0|1), strict (i32: 0|1),
  breach (String: release), st (String: waiting | offered | active | late_pending | refused | expired | betrayed |
  released | cancelled | settled), live (i32: 1|0), tfp (String), sentAt (f64), actAt (f64).

Enforcement points:
- Unified pair-protection lookup: `aimod_peace_hold(fac, peer)` (called by `roleplay.aimod_rpban`) and
  `emit_peace_hold_jump` (shared with `pactkeep.war_intent`) cover `pairs.py` voluntary war declarations (`dmz`, `bk`,
  `pguard`), order-war closure, vanilla hostile ops, and stale war-intent suppression.
- `peace.py` (`build_peace_gate`) checks `emit_peace_preapproved` AHEAD of leader, coalition, racer, and siege
  heuristics for exact bilateral Normal `ImproveRelations` pacts and calls `aimod_peace_activate` immediately on confirm.
- `pairs.py` (`build_pair_decide`, `PK_PLEDGE`) routes a waiting `seekTruce` as a Normal `ImproveRelations` offer
  respecting `maxInfluence`, actual treaty cost, cooldowns, and incoming equivalent pacts (never ForcePeace grace).
- `aimod_peace_tick` (per-faction chain tick after `build_goals`, before `dmz`/`pguard`/`bkprop`/`pdec`/`bkcamp`)
  handles War->Peace activation, reporting deadline `by` -> `late_pending`, refusal/timeout settlement, clean expiry
  with stale war-record cleanup, and immediate betrayal detection & restraint release."""
from rules.common import *  # noqa: F401,F403
from rules.bkstate import T_ANS, T_ANSF
from rules.councilobj import _pair_map
from rules.councilpledge import T_BOOL, T_CLASS, T_OBJECT, _int_field, _nonempty_str, _str_map
from rules.wrappers import _nul
from rules.goals import T_FLOAT, T_INT, _if_type, _only_fields, _typeof

PC_LIST = 'pcplgl'  # ObjectMap: Faction -> ArrayObj of live/pending commitment dynobjs
PC_DID = 'pcplgd'   # ObjectMap: Faction -> StringMap(Std.string(did) -> commitment dynobj)

SEEK_KEYS = ('kind', 'peer', 'by', 'keepUntil', 'maxInfluence', 'standDown', 'strict')
KEEP_KEYS = ('kind', 'peer', 'until', 'standDown')
REVISE_KEYS = ('kind', 'id', 'expectedRevision', 'replacement')
DEADLINE_MAX = 1e9  # finite upper sanity guard rejecting +inf game times


def _list_arr(fb, b, cx, fac, create):
    """hl.types.ArrayObj register: `fac`'s live peace commitment list (null when absent unless `create`)."""
    tab = _global_map(fb, b, cx, PC_LIST)
    got = b.call('haxe.ds.ObjectMap.get', tab, fb.dyn(fac))
    arr = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=arr)
    none, have = _uid('pca0'), _uid('pca1')
    fb.op('JNull', reg=got, offset=none)
    fb.op('SafeCast', dst=arr, src=got)
    fb.op('JAlways', offset=have)
    fb.label(none)
    if create:
        fb.op('Mov', dst=arr, src=_new_array(fb, b, cx))
        b.call('haxe.ds.ObjectMap.set', tab, fb.dyn(fac), fb.dyn(arr))
    fb.label(have)
    return arr


def _drop_live(fb, b, cx, fac):
    """Compact `PC_LIST[fac]` to keep only entries with `live == 1`."""
    arr = _list_arr(fb, b, cx, fac, False)
    done, lp = _uid('pcd'), _uid('pcl')
    fb.op('JNull', reg=arr, offset=done)
    nw = _new_array(fb, b, cx)
    i, lv = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    zi, one = b.const('i32', 0), b.const('i32', 1)
    fb.op('Mov', dst=i, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=b.field(arr, 'length'), offset=done + 'w')
    c = b.call('hl.types.ArrayObj.getDyn', arr, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=c, offset=lp)
    fb.op('DynGet', dst=lv, obj=c, field=cx.s('live'))
    fb.op('JNotEq', a=lv, b=one, offset=lp)
    b.call('hl.types.ArrayObj.push', nw, c)
    fb.op('JAlways', offset=lp)
    fb.label(done + 'w')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, PC_LIST), fb.dyn(fac), fb.dyn(nw))
    fb.label(done)


def _clear_war_records(fb, b, cx, fac, peer):
    """Drop stale war proposals (`pp1`, `pp2`, `pp3`) and WAR wake records (`pw0`, `pf0`, `pa0`) for `(fac, peer)`."""
    done = _uid('cwr')
    fb.op('JNull', reg=peer, offset=done)
    for name in ('pp1', 'pp2', 'pp3', 'pw0', 'pf0', 'pa0'):
        b.call('haxe.ds.ObjectMap.remove', _pair_map(fb, b, cx, name, fac), fb.dyn(peer))
    fb.label(done)


def _log_pcmd(fb, b, cx, helpers, fac, did, rev, pol, kind_s, stage_s, why_s, edid, peer_s, scope_s, by_i, until_i,
              cap_i, inf_i):
    """Emit one uniform `gcmd` event row for peace commands (every field statically typed str or int)."""
    _log_ev(fb, b, cx, helpers, 'gcmd', [
        ('f', fb.get(fac, 'kind')), ('did', did), ('rev', rev), ('pol', pol),
        ('kind', kind_s), ('stage', stage_s), ('why', why_s), ('edid', edid),
        ('peer', peer_s), ('scope', scope_s), ('by', by_i), ('until', until_i),
        ('cap', cap_i), ('inf', inf_i),
    ])


def _log_rec(fb, b, cx, helpers, fac, c, stage_s, why_s, edid, inf_i):
    """Log one `gcmd` row from commitment dynobj `c`."""
    i32, f64, string = cx.t('i32'), cx.t('f64'), cx.t('String')
    did, rev, pol, cap = (fb.reg(i32) for _ in range(4))
    by_f, un_f = fb.reg(f64), fb.reg(f64)
    k_s, p_s, sc_s = fb.reg(string), fb.reg(string), fb.reg(string)
    fb.op('DynGet', dst=did, obj=c, field=cx.s('did'))
    fb.op('DynGet', dst=rev, obj=c, field=cx.s('rev'))
    fb.op('DynGet', dst=pol, obj=c, field=cx.s('pol'))
    fb.op('DynGet', dst=cap, obj=c, field=cx.s('maxInf'))
    fb.op('DynGet', dst=by_f, obj=c, field=cx.s('by'))
    fb.op('DynGet', dst=un_f, obj=c, field=cx.s('until'))
    fb.op('DynGet', dst=k_s, obj=c, field=cx.s('kind'))
    fb.op('DynGet', dst=p_s, obj=c, field=cx.s('peer'))
    fb.op('DynGet', dst=sc_s, obj=c, field=cx.s('scope'))
    _log_pcmd(fb, b, cx, helpers, fac, did, rev, pol, k_s, stage_s, why_s, edid, p_s, sc_s,
              b.to_int(by_f), b.to_int(un_f), cap, inf_i)


def _num_field(fb, b, cx, obj, name, dst, bad):
    """f64 register `dst` = finite numeric field `name` of dyn `obj` (0 < val < DEADLINE_MAX), else jump to `bad`."""
    v = _nul(fb, cx.t('dyn'))
    _if_type(fb, b, fb.get(obj, name), (T_INT, T_FLOAT), v)
    fb.op('JNull', reg=v, offset=bad)
    fb.op('SafeCast', dst=dst, src=v)
    ok1, ok2 = _uid('nf1'), _uid('nf2')
    fb.op('JSGt', a=dst, b=b.const('f64', 0), offset=ok1)
    fb.op('JAlways', offset=bad)
    fb.label(ok1)
    fb.op('JSLt', a=dst, b=b.const('f64', DEADLINE_MAX), offset=ok2)
    fb.op('JAlways', offset=bad)
    fb.label(ok2)


def _opt_bool_field(fb, b, cx, obj, name, dst, bad):
    """i32 register `dst` = 1 if optional bool field `name` is true, 0 if absent/null/false; jump to `bad` on bad type."""
    zi, one = b.const('i32', 0), b.const('i32', 1)
    done = _uid('obf')
    fb.op('Mov', dst=dst, src=zi)
    v = fb.get(obj, name)
    fb.op('JNull', reg=v, offset=done)
    fb.op('JNotEq', a=_typeof(fb, b, v), b=b.const('i32', T_BOOL), offset=bad)
    fb.op('JFalse', cond=b.cast(v, 'bool'), offset=done)
    fb.op('Mov', dst=dst, src=one)
    fb.label(done)


def _resolve_peer(fb, b, cx, st, fac, peer_str, out_pef, bad):
    """Resolve living peer faction matching `peer_str` (not `fac`) into `out_pef` (`ent.Faction`), else jump to `bad`."""
    zi = b.const('i32', 0)
    ak = b.field(fac, 'kind')
    fb.op('JNull', reg=ak, offset=bad)
    fb.op('JEq', a=b.call('String.__compare', peer_str, fb.dyn(ak)), b=zi, offset=bad)
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=bad)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=zi)
    lp, found = _uid('rpl'), _uid('rpf')
    b.loop_head(lp)
    fb.op('JSGte', a=k, b=b.field(facs, 'length'), offset=bad)
    f = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, k), 'ent.Faction')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=f, offset=lp)
    fb.op('JEq', a=f, b=fac, offset=lp)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', f), offset=lp)
    fk = b.field(f, 'kind')
    fb.op('JNull', reg=fk, offset=lp)
    fb.op('JNotEq', a=b.call('String.__compare', peer_str, fb.dyn(fk)), b=zi, offset=lp)
    fb.op('Mov', dst=out_pef, src=f)
    fb.label(found)


def _find_live_pair(fb, b, cx, fac, peer_str, t_reg, out_c, miss):
    """Set dyn `out_c` to the live, non-expired commitment of `fac` on `peer_str`, else null and jump to `miss`.
    Lazily expires any stale entry whose `until <= t_reg` so expired entries never block new admissions."""
    zi, one = b.const('i32', 0), b.const('i32', 1)
    fb.op('Null', dst=out_c)
    arr = _list_arr(fb, b, cx, fac, False)
    fb.op('JNull', reg=arr, offset=miss)
    k, lv = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    un = fb.reg(cx.t('f64'))
    lp, hit = _uid('flp'), _uid('flh')
    fb.op('Mov', dst=k, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=k, b=b.field(arr, 'length'), offset=miss)
    c = b.call('hl.types.ArrayObj.getDyn', arr, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=c, offset=lp)
    fb.op('DynGet', dst=lv, obj=c, field=cx.s('live'))
    fb.op('JNotEq', a=lv, b=one, offset=lp)
    fb.op('JNotEq', a=b.call('String.__compare', peer_str, fb.get(c, 'peer')), b=zi, offset=lp)
    fb.op('DynGet', dst=un, obj=c, field=cx.s('until'))
    fb.op('JSGte', a=t_reg, b=un, offset=lp)
    fb.op('Mov', dst=out_c, src=c)
    fb.label(hit)


def emit_peace_hold_jump(fb, b, cx, fac, peer, t_reg, hit_label):
    """Jump to `hit_label` when `fac` holds an active peace commitment (or explicit `standDown` during talks)
    protecting `peer` (null `peer` = any protected peer). If an active commitment's pair is already at War
    (betrayal detected before tick ran), it does NOT hold so defense responds immediately."""
    done, lp, chk_st, chk_sd = _uid('phdn'), _uid('phlp'), _uid('phst'), _uid('phsd')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    arr = _list_arr(fb, b, cx, fac, False)
    fb.op('JNull', reg=arr, offset=done)
    st = _state(fb, b, cx)
    pk = fb.reg(cx.t('String'))
    fb.op('Null', dst=pk)
    if peer is not None:
        pk_ok = _uid('phpk')
        fb.op('JNull', reg=peer, offset=pk_ok)
        fb.op('Mov', dst=pk, src=b.field(peer, 'kind'))
        fb.op('JNull', reg=pk, offset=done)
        fb.label(pk_ok)
    k, lv, sd = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    un = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=k, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=k, b=b.field(arr, 'length'), offset=done)
    c = b.call('hl.types.ArrayObj.getDyn', arr, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=c, offset=lp)
    fb.op('DynGet', dst=lv, obj=c, field=cx.s('live'))
    fb.op('JNotEq', a=lv, b=one, offset=lp)
    fb.op('DynGet', dst=un, obj=c, field=cx.s('until'))
    fb.op('JSGte', a=t_reg, b=un, offset=lp)
    fb.op('JNull', reg=pk, offset=chk_st)
    fb.op('JNotEq', a=b.call('String.__compare', pk, fb.get(c, 'peer')), b=zi, offset=lp)
    fb.label(chk_st)
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('active'), fb.get(c, 'st')), b=zi, offset=chk_sd)
    # Active peace: release immediately if pair flipped back to War (betrayal before tick)
    pef = b.as_a(fb.get(c, 'pef'), 'ent.Faction', hit_label)
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, pef), offset=lp)
    fb.op('JAlways', offset=hit_label)
    fb.label(chk_sd)
    # Explicit stand-down during talks (never silently conceded when sdown == 0)
    fb.op('DynGet', dst=sd, obj=c, field=cx.s('sdown'))
    fb.op('JEq', a=sd, b=one, offset=hit_label)
    fb.op('JAlways', offset=lp)
    fb.label(done)


def emit_peace_rpblk_fill(fb, b, cx, fac, victim, by_reg, until_reg):
    """Fill `by_reg` = `'peace'` and `until_reg` = int(`c.until`) for `rpblk` when `victim` is protected by a peace
    commitment (called by `pairs._rpblk_row` when `rptab` had no matching entry)."""
    done, lp = _uid('prbd'), _uid('prbl')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    arr = _list_arr(fb, b, cx, fac, False)
    fb.op('JNull', reg=arr, offset=done)
    vk = b.field(victim, 'kind')
    fb.op('JNull', reg=vk, offset=done)
    t = b.field(_state(fb, b, cx), 'time')
    k, lv = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    un = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=k, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=k, b=b.field(arr, 'length'), offset=done)
    c = b.call('hl.types.ArrayObj.getDyn', arr, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=c, offset=lp)
    fb.op('DynGet', dst=lv, obj=c, field=cx.s('live'))
    fb.op('JNotEq', a=lv, b=one, offset=lp)
    fb.op('JNotEq', a=b.call('String.__compare', vk, fb.get(c, 'peer')), b=zi, offset=lp)
    fb.op('DynGet', dst=un, obj=c, field=cx.s('until'))
    fb.op('JSGte', a=t, b=un, offset=lp)
    fb.op('Mov', dst=by_reg, src=fb.dyn(fb.string('peace')))
    fb.op('Mov', dst=until_reg, src=fb.dyn(b.to_int(un)))
    fb.label(done)


def emit_peace_preapproved(fb, b, cx, fac, sender, st, no_label):
    """Fall through when `fac` has a preapproved pending `seekTruce` commitment for `sender` (`waiting` with `t < by`,
    or `offered`/`late_pending` with `t < until`); else jump to `no_label`."""
    zi, one = b.const('i32', 0), b.const('i32', 1)
    arr = _list_arr(fb, b, cx, fac, False)
    fb.op('JNull', reg=arr, offset=no_label)
    sk = b.field(sender, 'kind')
    fb.op('JNull', reg=sk, offset=no_label)
    t = b.field(st, 'time')
    k, lv = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    un, by_f = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    lp, chk_w, ok = _uid('ppl'), _uid('ppw'), _uid('ppo')
    fb.op('Mov', dst=k, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=k, b=b.field(arr, 'length'), offset=no_label)
    c = b.call('hl.types.ArrayObj.getDyn', arr, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=c, offset=lp)
    fb.op('DynGet', dst=lv, obj=c, field=cx.s('live'))
    fb.op('JNotEq', a=lv, b=one, offset=lp)
    fb.op('JNotEq', a=b.call('String.__compare', sk, fb.get(c, 'peer')), b=zi, offset=lp)
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('seekTruce'), fb.get(c, 'kind')), b=zi, offset=lp)
    fb.op('DynGet', dst=un, obj=c, field=cx.s('until'))
    fb.op('JSGte', a=t, b=un, offset=lp)
    cs = fb.get(c, 'st')
    fb.op('JEq', a=b.call('String.__compare', fb.string('offered'), cs), b=zi, offset=ok)
    fb.op('JEq', a=b.call('String.__compare', fb.string('late_pending'), cs), b=zi, offset=ok)
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('waiting'), cs), b=zi, offset=lp)
    fb.label(chk_w)
    fb.op('DynGet', dst=by_f, obj=c, field=cx.s('by'))
    fb.op('JSGte', a=t, b=by_f, offset=lp)
    fb.label(ok)


def emit_peace_find_waiting(fb, b, cx, fac, x, t_reg, out_c, no_label):
    """Set dyn `out_c` to a live `waiting` `seekTruce` commitment of `fac` for `x` with `t < by` and `t < until`,
    and fall through; else set `out_c = null` and jump to `no_label`."""
    zi, one = b.const('i32', 0), b.const('i32', 1)
    fb.op('Null', dst=out_c)
    arr = _list_arr(fb, b, cx, fac, False)
    fb.op('JNull', reg=arr, offset=no_label)
    xk = b.field(x, 'kind')
    fb.op('JNull', reg=xk, offset=no_label)
    k, lv = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    un, by_f = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    lp, hit = _uid('fwl'), _uid('fwh')
    fb.op('Mov', dst=k, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=k, b=b.field(arr, 'length'), offset=no_label)
    c = b.call('hl.types.ArrayObj.getDyn', arr, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=c, offset=lp)
    fb.op('DynGet', dst=lv, obj=c, field=cx.s('live'))
    fb.op('JNotEq', a=lv, b=one, offset=lp)
    fb.op('JNotEq', a=b.call('String.__compare', xk, fb.get(c, 'peer')), b=zi, offset=lp)
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('seekTruce'), fb.get(c, 'kind')), b=zi, offset=lp)
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('waiting'), fb.get(c, 'st')), b=zi, offset=lp)
    fb.op('DynGet', dst=un, obj=c, field=cx.s('until'))
    fb.op('JSGte', a=t_reg, b=un, offset=lp)
    fb.op('DynGet', dst=by_f, obj=c, field=cx.s('by'))
    fb.op('JSGte', a=t_reg, b=by_f, offset=lp)
    fb.op('Mov', dst=out_c, src=c)
    fb.label(hit)


def emit_peace_mark_offered(fb, b, cx, helpers, fac, x, c, t_reg, pquote_reg):
    """Mark `seekTruce` commitment `c` as `offered` at `t_reg` and emit `gcmd stage=offered`."""
    skip_ans = _uid('pmo')
    # Clear any earlier answer from `x` in T_ANS/T_ANSF so a prior trade decline is not mistaken for this offer's answer
    afm = _global_map(fb, b, cx, T_ANSF)
    prev_af = b.call('haxe.ds.ObjectMap.get', afm, fb.dyn(fac))
    fb.op('JNull', reg=prev_af, offset=skip_ans)
    fb.op('JNotEq', a=prev_af, b=fb.dyn(x), offset=skip_ans)
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, T_ANS), fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', afm, fb.dyn(fac))
    fb.label(skip_ans)
    b.put(c, 'st', fb.string('offered'))
    b.put(c, 'sentAt', t_reg)
    _log_rec(fb, b, cx, helpers, fac, c, fb.string('offered'), fb.string('ok'),
             b.const('i32', 0), b.to_int(pquote_reg))


def _store_commitment(fb, b, cx, fac, did, rev, pol, exrev, kind_lit, peer_str, pef, scope_lit,
                      start_f, by_f, until_f, max_inf, sdown, strict, st_lit, live_i, tfp, sent_f, act_f,
                      push_live=True):
    """Allocate and store a peace commitment dynobj in `PC_DID[fac]` (and `PC_LIST[fac]` when `push_live`)."""
    c = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=c)
    b.put(c, 'did', did)
    b.put(c, 'rev', rev)
    b.put(c, 'pol', pol)
    b.put(c, 'exrev', exrev)
    b.put(c, 'kind', fb.string(kind_lit))
    b.put(c, 'peer', peer_str)
    b.put(c, 'pef', pef)
    b.put(c, 'scope', fb.string(scope_lit))
    b.put(c, 'start', start_f)
    b.put(c, 'by', by_f)
    b.put(c, 'until', until_f)
    b.put(c, 'maxInf', max_inf)
    b.put(c, 'sdown', sdown)
    b.put(c, 'strict', strict)
    b.put(c, 'breach', fb.string('release'))
    b.put(c, 'st', fb.string(st_lit))
    b.put(c, 'live', live_i)
    b.put(c, 'tfp', tfp)
    b.put(c, 'sentAt', sent_f)
    b.put(c, 'actAt', act_f)
    did_map = _str_map(fb, b, cx, PC_DID, fac)
    b.call('haxe.ds.StringMap.set', did_map, b.call('$Std.string', fb.dyn(did)), fb.dyn(c))
    if push_live:
        arr = _list_arr(fb, b, cx, fac, True)
        b.call('hl.types.ArrayObj.push', arr, fb.dyn(c))
    return c


def build_peace_hold(cx, helpers):
    """aimod_peace_hold(fac: ent.Faction, peer: ent.Faction) -> bool.
    Unified pair-protection query called by `roleplay.aimod_rpban`. `peer == null`: any active hold."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Faction')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    t = b.field(_state(fb, b, cx), 'time')
    emit_peace_hold_jump(fb, b, cx, 0, 1, t, 'hit')
    fb.op('JAlways', offset='end')
    fb.label('hit')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=res)
    return fb.build()


def build_peace_activate(cx, helpers):
    """aimod_peace_activate(fac: ent.Faction, peer: ent.Faction, st: logic.state.State) -> void.
    Called immediately by `peace.build_peace_gate` on confirming a preapproved exact bilateral pact, activating
    protection before any other decision can undo it."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Faction'), cx.t('logic.state.State')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    zi, one = b.const('i32', 0), b.const('i32', 1)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNull', reg=2, offset='end')
    arr = _list_arr(fb, b, cx, 0, False)
    fb.op('JNull', reg=arr, offset='end')
    pk = b.field(1, 'kind')
    fb.op('JNull', reg=pk, offset='end')
    t = b.field(2, 'time')
    k, lv = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    un = fb.reg(cx.t('f64'))
    why_s = fb.reg(cx.t('String'))
    fb.op('Mov', dst=k, src=zi)
    b.loop_head('pa_lp')
    fb.op('JSGte', a=k, b=b.field(arr, 'length'), offset='end')
    c = b.call('hl.types.ArrayObj.getDyn', arr, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=c, offset='pa_lp')
    fb.op('DynGet', dst=lv, obj=c, field=cx.s('live'))
    fb.op('JNotEq', a=lv, b=one, offset='pa_lp')
    fb.op('JNotEq', a=b.call('String.__compare', pk, fb.get(c, 'peer')), b=zi, offset='pa_lp')
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('seekTruce'), fb.get(c, 'kind')), b=zi, offset='pa_lp')
    fb.op('JEq', a=b.call('String.__compare', fb.string('active'), fb.get(c, 'st')), b=zi, offset='pa_lp')
    fb.op('DynGet', dst=un, obj=c, field=cx.s('until'))
    fb.op('JSGte', a=t, b=un, offset='pa_lp')
    fb.op('Mov', dst=why_s, src=fb.string('accepted_in'))
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('late_pending'), fb.get(c, 'st')), b=zi, offset='pa_go')
    fb.op('Mov', dst=why_s, src=fb.string('late_accepted'))
    fb.label('pa_go')
    b.put(c, 'st', fb.string('active'))
    b.put(c, 'actAt', t)
    _clear_war_records(fb, b, cx, 0, 1)
    _log_rec(fb, b, cx, helpers, 0, c, fb.string('active'), why_s, zi, zi)
    fb.label('end')
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=void)
    return fb.build()


def build_keep_peace_cmd(cx, helpers, new_ids):
    """aimod_cmd_keep_peace(fac, st, u, rec) -> String.
    Admits v4 `keepPeace(peer, until, standDown?)`. Requires existing Peace (`!areAtWar`) and `until > state.time`.
    Activates protection immediately without sending a treaty; releases command slot immediately."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('logic.state.State'), cx.t('dyn'), cx.t('dyn')], cx.t('String'))
    b = B(fb)
    i32, f64, string = cx.t('i32'), cx.t('f64'), cx.t('String')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    neg1f = b.const('f64', -1)
    res = fb.reg(string)
    fb.op('Mov', dst=res, src=fb.string('error'))
    did, rev, pol, exrev, edid, sdown = (fb.reg(i32) for _ in range(6))
    for reg in (did, rev, pol, exrev, edid, sdown):
        fb.op('Mov', dst=reg, src=zi)
    un_f, t = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=un_f, src=b.const('f64', 0))
    fb.op('Mov', dst=t, src=b.const('f64', 0))
    pstr = fb.reg(string)
    fb.op('Mov', dst=pstr, src=fb.string('-'))
    pef = _nul(fb, cx.t('ent.Faction'))
    guard = fb.try_()
    fb.op('SafeCast', dst=did, src=fb.get(2, 'decisionId'))
    fb.op('SafeCast', dst=rev, src=fb.get(2, 'revision'))
    fb.op('SafeCast', dst=pol, src=fb.get(2, 'policyRev'))
    fb.op('SafeCast', dst=exrev, src=fb.get(2, 'expectedRev'))
    fb.op('Mov', dst=t, src=b.field(1, 'time'))
    act = fb.get(2, 'action')
    fb.op('Mov', dst=res, src=fb.string('field'))
    _only_fields(fb, b, cx, act, KEEP_KEYS, 'rej')
    fb.op('Mov', dst=res, src=fb.string('peer'))
    _nonempty_str(fb, b, cx, fb.get(act, 'peer'), pstr, 'rej')
    _resolve_peer(fb, b, cx, 1, 0, pstr, pef, 'rej')
    fb.op('Mov', dst=res, src=fb.string('deadline'))
    _num_field(fb, b, cx, act, 'until', un_f, 'rej')
    fb.op('JSLte', a=un_f, b=t, offset='rej_val')
    fb.op('Mov', dst=res, src=fb.string('field'))
    _opt_bool_field(fb, b, cx, act, 'standDown', sdown, 'rej_val')
    # Canonical fingerprint: keepPeace|peer|until|sdown
    sep = fb.string('|')
    tfp = b.call('$String.__add__', fb.string('keepPeace|'), pstr)
    tfp = b.call('$String.__add__', tfp, sep)
    tfp = b.call('$String.__add__', tfp, b.call('$Std.string', fb.dyn(un_f)))
    tfp = b.call('$String.__add__', tfp, sep)
    tfp = b.call('$String.__add__', tfp, b.call('$Std.string', fb.dyn(sdown)))
    # Duplicate decisionId check
    did_map = _str_map(fb, b, cx, PC_DID, 0)
    old_d = b.call('haxe.ds.StringMap.get', did_map, b.call('$Std.string', fb.dyn(did)))
    fb.op('JNull', reg=old_d, offset='chk_conf')
    old_tfp = fb.reg(string)
    fb.op('DynGet', dst=old_tfp, obj=old_d, field=cx.s('tfp'))
    fb.op('JNotEq', a=b.call('String.__compare', tfp, fb.dyn(old_tfp)), b=zi, offset='did_conf')
    old_st = fb.reg(string)
    fb.op('DynGet', dst=old_st, obj=old_d, field=cx.s('st'))
    b.put(3, 'ph', old_st)
    fb.op('Mov', dst=res, src=fb.string('dupcmd'))
    fb.op('JAlways', offset='end')
    fb.label('did_conf')
    fb.op('Mov', dst=edid, src=did)
    fb.op('Mov', dst=res, src=fb.string('conflict'))
    fb.op('JAlways', offset='rej_val')
    # Conflicting live commitment on directed pair (fac, peer)
    fb.label('chk_conf')
    cur_c = _nul(fb, cx.t('dyn'))
    _find_live_pair(fb, b, cx, 0, pstr, t, cur_c, 'chk_peace')
    fb.op('DynGet', dst=edid, obj=cur_c, field=cx.s('did'))
    fb.op('Mov', dst=res, src=fb.string('conflict'))
    fb.op('JAlways', offset='rej_val')
    # Requires existing Peace right now
    fb.label('chk_peace')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', 1, 0, pef), offset='admit')
    fb.op('Mov', dst=res, src=fb.string('not_at_peace'))
    _log_pcmd(fb, b, cx, helpers, 0, did, rev, pol, fb.string('keepPeace'), fb.string('refused'),
              res, zi, pstr, fb.string('no_war'), zi, b.to_int(un_f), zi, zi)
    fb.op('JAlways', offset='end')
    # Admit: activate immediate protection through until, drop stale war records
    fb.label('admit')
    _store_commitment(fb, b, cx, 0, did, rev, pol, exrev, 'keepPeace', pstr, fb.dyn(pef), 'no_war',
                      t, t, un_f, zi, sdown, zi, 'active', one, tfp, neg1f, t)
    _clear_war_records(fb, b, cx, 0, pef)
    _log_pcmd(fb, b, cx, helpers, 0, did, rev, pol, fb.string('keepPeace'), fb.string('active'),
              fb.string('ok'), zi, pstr, fb.string('no_war'), zi, b.to_int(un_f), zi, zi)
    fb.op('Null', dst=res)
    fb.op('JAlways', offset='end')
    fb.label('rej')
    _log_pcmd(fb, b, cx, helpers, 0, did, rev, pol, fb.string('keepPeace'), fb.string('rejected'),
              res, edid, fb.string('-'), fb.string('no_war'), zi, zi, zi, zi)
    fb.op('JAlways', offset='end')
    fb.label('rej_val')
    _log_pcmd(fb, b, cx, helpers, 0, did, rev, pol, fb.string('keepPeace'), fb.string('rejected'),
              res, edid, pstr, fb.string('no_war'), zi, b.to_int(un_f), zi, zi)
    fb.label('end')
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=res)
    fid = fb.build()
    new_ids.add(fid)
    return fid


def build_seek_truce_cmd(cx, helpers, new_ids):
    """aimod_cmd_seek_truce(fac, st, u, rec) -> String.
    Admits v4 `seekTruce(peer, by, keepUntil, maxInfluence, standDown?, strict?)`.
    If already at Peace: activates protection through `keepUntil` immediately without sending a duplicate pact.
    If at War: records `waiting` commitment routed through `pairs.py` (`PK_PLEDGE`) and preapproved in `peace.py`."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('logic.state.State'), cx.t('dyn'), cx.t('dyn')], cx.t('String'))
    b = B(fb)
    i32, f64, string = cx.t('i32'), cx.t('f64'), cx.t('String')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    neg1f = b.const('f64', -1)
    res = fb.reg(string)
    fb.op('Mov', dst=res, src=fb.string('error'))
    did, rev, pol, exrev, edid, cap, sdown, strict = (fb.reg(i32) for _ in range(8))
    for reg in (did, rev, pol, exrev, edid, cap, sdown, strict):
        fb.op('Mov', dst=reg, src=zi)
    by_f, un_f, t, win = (fb.reg(f64) for _ in range(4))
    for reg in (by_f, un_f, t, win):
        fb.op('Mov', dst=reg, src=b.const('f64', 0))
    pstr = fb.reg(string)
    fb.op('Mov', dst=pstr, src=fb.string('-'))
    pef = _nul(fb, cx.t('ent.Faction'))
    guard = fb.try_()
    fb.op('SafeCast', dst=did, src=fb.get(2, 'decisionId'))
    fb.op('SafeCast', dst=rev, src=fb.get(2, 'revision'))
    fb.op('SafeCast', dst=pol, src=fb.get(2, 'policyRev'))
    fb.op('SafeCast', dst=exrev, src=fb.get(2, 'expectedRev'))
    fb.op('Mov', dst=t, src=b.field(1, 'time'))
    act = fb.get(2, 'action')
    fb.op('Mov', dst=res, src=fb.string('field'))
    _only_fields(fb, b, cx, act, SEEK_KEYS, 'rej')
    fb.op('Mov', dst=res, src=fb.string('peer'))
    _nonempty_str(fb, b, cx, fb.get(act, 'peer'), pstr, 'rej')
    _resolve_peer(fb, b, cx, 1, 0, pstr, pef, 'rej')
    fb.op('Mov', dst=res, src=fb.string('deadline'))
    _num_field(fb, b, cx, act, 'by', by_f, 'rej')
    _num_field(fb, b, cx, act, 'keepUntil', un_f, 'rej')
    fb.op('JSLte', a=by_f, b=t, offset='rej_val')
    fb.op('JSLte', a=un_f, b=t, offset='rej_val')
    fb.op('JSLt', a=un_f, b=by_f, offset='rej_val')
    fb.op('Mov', dst=res, src=fb.string('cap'))
    _int_field(fb, b, cx, act, 'maxInfluence', cap, 'rej_val')
    fb.op('JSLt', a=cap, b=zi, offset='rej_val')
    fb.op('Mov', dst=res, src=fb.string('field'))
    _opt_bool_field(fb, b, cx, act, 'standDown', sdown, 'rej_val')
    _opt_bool_field(fb, b, cx, act, 'strict', strict, 'rej_val')
    # Canonical fingerprint: seekTruce|peer|by|keepUntil|maxInf|sdown|strict
    sep = fb.string('|')
    tfp = b.call('$String.__add__', fb.string('seekTruce|'), pstr)
    for part in (by_f, un_f, cap, sdown, strict):
        tfp = b.call('$String.__add__', tfp, sep)
        tfp = b.call('$String.__add__', tfp, b.call('$Std.string', fb.dyn(part)))
    # Duplicate decisionId check
    did_map = _str_map(fb, b, cx, PC_DID, 0)
    old_d = b.call('haxe.ds.StringMap.get', did_map, b.call('$Std.string', fb.dyn(did)))
    fb.op('JNull', reg=old_d, offset='chk_conf')
    old_tfp = fb.reg(string)
    fb.op('DynGet', dst=old_tfp, obj=old_d, field=cx.s('tfp'))
    fb.op('JNotEq', a=b.call('String.__compare', tfp, fb.dyn(old_tfp)), b=zi, offset='did_conf')
    old_st = fb.reg(string)
    fb.op('DynGet', dst=old_st, obj=old_d, field=cx.s('st'))
    b.put(3, 'ph', old_st)
    fb.op('Mov', dst=res, src=fb.string('dupcmd'))
    fb.op('JAlways', offset='end')
    fb.label('did_conf')
    fb.op('Mov', dst=edid, src=did)
    fb.op('Mov', dst=res, src=fb.string('conflict'))
    fb.op('JAlways', offset='rej_val')
    # Conflicting live commitment on directed pair (fac, peer)
    fb.label('chk_conf')
    cur_c = _nul(fb, cx.t('dyn'))
    _find_live_pair(fb, b, cx, 0, pstr, t, cur_c, 'chk_war')
    fb.op('DynGet', dst=edid, obj=cur_c, field=cx.s('did'))
    fb.op('Mov', dst=res, src=fb.string('conflict'))
    fb.op('JAlways', offset='rej_val')
    # Check War vs already Peace
    fb.label('chk_war')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', 1, 0, pef), offset='at_war')
    # Already at Peace: activate protection immediately without sending a duplicate pact
    _store_commitment(fb, b, cx, 0, did, rev, pol, exrev, 'seekTruce', pstr, fb.dyn(pef), 'truce',
                      t, by_f, un_f, cap, sdown, strict, 'active', one, tfp, neg1f, t)
    _clear_war_records(fb, b, cx, 0, pef)
    _log_pcmd(fb, b, cx, helpers, 0, did, rev, pol, fb.string('seekTruce'), fb.string('active'),
              fb.string('already_peace'), zi, pstr, fb.string('truce'), b.to_int(by_f), b.to_int(un_f), cap, zi)
    fb.op('Null', dst=res)
    fb.op('JAlways', offset='end')
    # At War: check strict cutoff window (full engine answer window PD_HOLD must fit before `by`)
    fb.label('at_war')
    fb.op('JNotEq', a=strict, b=one, offset='admit_wait')
    fb.op('Sub', dst=win, a=by_f, b=t)
    fb.op('JSGte', a=win, b=b.const('f64', PD_HOLD), offset='admit_wait')
    fb.op('Mov', dst=res, src=fb.string('strict_window'))
    _log_pcmd(fb, b, cx, helpers, 0, did, rev, pol, fb.string('seekTruce'), fb.string('refused'),
              res, zi, pstr, fb.string('truce'), b.to_int(by_f), b.to_int(un_f), cap, zi)
    fb.op('JAlways', offset='end')
    fb.label('admit_wait')
    _store_commitment(fb, b, cx, 0, did, rev, pol, exrev, 'seekTruce', pstr, fb.dyn(pef), 'truce',
                      t, by_f, un_f, cap, sdown, strict, 'waiting', one, tfp, neg1f, neg1f)
    _log_pcmd(fb, b, cx, helpers, 0, did, rev, pol, fb.string('seekTruce'), fb.string('waiting'),
              fb.string('ok'), zi, pstr, fb.string('truce'), b.to_int(by_f), b.to_int(un_f), cap, zi)
    fb.op('Null', dst=res)
    fb.op('JAlways', offset='end')
    fb.label('rej')
    _log_pcmd(fb, b, cx, helpers, 0, did, rev, pol, fb.string('seekTruce'), fb.string('rejected'),
              res, edid, fb.string('-'), fb.string('truce'), zi, zi, cap, zi)
    fb.op('JAlways', offset='end')
    fb.label('rej_val')
    _log_pcmd(fb, b, cx, helpers, 0, did, rev, pol, fb.string('seekTruce'), fb.string('rejected'),
              res, edid, pstr, fb.string('truce'), b.to_int(by_f), b.to_int(un_f), cap, zi)
    fb.label('end')
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=res)
    fid = fb.build()
    new_ids.add(fid)
    return fid


def build_revise_cmd(cx, helpers, new_ids):
    """aimod_cmd_revise(fac, st, u, rec) -> String.
    Admits v4 `reviseDecision(id, expectedRevision, replacement)`.
    Withdraws (replacement == null) or atomically replaces (replacement is seekTruce/keepPeace) a pending `waiting`
    instruction when `expectedRevision == target.rev`. Refuses rewriting an already-sent offer (`already_sent`),
    silently erasing an active accepted peace promise (`active_commitment`), or modifying a terminal record."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('logic.state.State'), cx.t('dyn'), cx.t('dyn')], cx.t('String'))
    b = B(fb)
    i32, f64, string = cx.t('i32'), cx.t('f64'), cx.t('String')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    neg1f = b.const('f64', -1)
    res = fb.reg(string)
    fb.op('Mov', dst=res, src=fb.string('error'))
    did, rev, pol, exrev, tid, trev, exp_r, lv = (fb.reg(i32) for _ in range(8))
    for reg in (did, rev, pol, exrev, tid, trev, exp_r, lv):
        fb.op('Mov', dst=reg, src=zi)
    t = fb.reg(f64)
    fb.op('Mov', dst=t, src=b.const('f64', 0))
    pstr = fb.reg(string)
    fb.op('Mov', dst=pstr, src=fb.string('-'))
    guard = fb.try_()
    fb.op('SafeCast', dst=did, src=fb.get(2, 'decisionId'))
    fb.op('SafeCast', dst=rev, src=fb.get(2, 'revision'))
    fb.op('SafeCast', dst=pol, src=fb.get(2, 'policyRev'))
    fb.op('SafeCast', dst=exrev, src=fb.get(2, 'expectedRev'))
    fb.op('Mov', dst=t, src=b.field(1, 'time'))
    act = fb.get(2, 'action')
    fb.op('Mov', dst=res, src=fb.string('field'))
    _only_fields(fb, b, cx, act, REVISE_KEYS, 'rej')
    _int_field(fb, b, cx, act, 'id', tid, 'rej')
    fb.op('JSLt', a=tid, b=one, offset='rej')
    _int_field(fb, b, cx, act, 'expectedRevision', exp_r, 'rej')
    fb.op('JSLt', a=exp_r, b=zi, offset='rej')
    repl = fb.get(act, 'replacement')
    fb.op('JNull', reg=repl, offset='repl_ok')
    fb.op('JNotEq', a=_typeof(fb, b, repl), b=b.const('i32', T_OBJECT), offset='rej')
    fb.label('repl_ok')
    # Canonical fingerprint for duplicate reviseDecision check
    sep = fb.string('|')
    tfp = b.call('$String.__add__', fb.string('revise|'), b.call('$Std.string', fb.dyn(tid)))
    tfp = b.call('$String.__add__', tfp, sep)
    tfp = b.call('$String.__add__', tfp, b.call('$Std.string', fb.dyn(exp_r)))
    tfp = b.call('$String.__add__', tfp, sep)
    tfp = b.call('$String.__add__', tfp, b.call('$Std.string', repl))
    did_map = _str_map(fb, b, cx, PC_DID, 0)
    old_d = b.call('haxe.ds.StringMap.get', did_map, b.call('$Std.string', fb.dyn(did)))
    fb.op('JNull', reg=old_d, offset='find_tgt')
    old_tfp = fb.reg(string)
    fb.op('DynGet', dst=old_tfp, obj=old_d, field=cx.s('tfp'))
    fb.op('JNotEq', a=b.call('String.__compare', tfp, fb.dyn(old_tfp)), b=zi, offset='did_conf')
    old_st = fb.reg(string)
    fb.op('DynGet', dst=old_st, obj=old_d, field=cx.s('st'))
    b.put(3, 'ph', old_st)
    fb.op('Mov', dst=res, src=fb.string('dupcmd'))
    fb.op('JAlways', offset='end')
    fb.label('did_conf')
    fb.op('Mov', dst=tid, src=did)
    fb.op('Mov', dst=res, src=fb.string('conflict'))
    fb.op('JAlways', offset='rej')
    # Look up target decision in PC_DID[fac]
    fb.label('find_tgt')
    fb.op('Mov', dst=res, src=fb.string('not_found'))
    tgt = b.call('haxe.ds.StringMap.get', did_map, b.call('$Std.string', fb.dyn(tid)))
    fb.op('JNull', reg=tgt, offset='rej')
    fb.op('DynGet', dst=pstr, obj=tgt, field=cx.s('peer'))
    fb.op('DynGet', dst=trev, obj=tgt, field=cx.s('rev'))
    fb.op('Mov', dst=res, src=fb.string('stale'))
    fb.op('JNotEq', a=exp_r, b=trev, offset='rej')
    fb.op('DynGet', dst=lv, obj=tgt, field=cx.s('live'))
    fb.op('Mov', dst=res, src=fb.string('terminal'))
    fb.op('JNotEq', a=lv, b=one, offset='rej')
    tst = fb.get(tgt, 'st')
    fb.op('Mov', dst=res, src=fb.string('active_commitment'))
    fb.op('JEq', a=b.call('String.__compare', fb.string('active'), tst), b=zi, offset='rej')
    fb.op('Mov', dst=res, src=fb.string('already_sent'))
    fb.op('JEq', a=b.call('String.__compare', fb.string('offered'), tst), b=zi, offset='rej')
    fb.op('JEq', a=b.call('String.__compare', fb.string('late_pending'), tst), b=zi, offset='rej')
    fb.op('Mov', dst=res, src=fb.string('terminal'))
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('waiting'), tst), b=zi, offset='rej')
    # Target is pending `waiting`: withdraw (repl == null) or atomically replace (seekTruce / keepPeace)
    fb.op('JNotNull', reg=repl, offset='do_repl')
    b.put(tgt, 'st', fb.string('cancelled'))
    b.put(tgt, 'live', zi)
    _drop_live(fb, b, cx, 0)
    _log_rec(fb, b, cx, helpers, 0, tgt, fb.string('cancelled'), fb.string('revised'), did, zi)
    _store_commitment(fb, b, cx, 0, did, rev, pol, exrev, 'reviseDecision', pstr, _nul(fb, cx.t('dyn')), 'revise',
                      t, t, t, zi, zi, zi, 'settled', zi, tfp, neg1f, neg1f, push_live=False)
    _log_pcmd(fb, b, cx, helpers, 0, did, rev, pol, fb.string('reviseDecision'), fb.string('settled'),
              fb.string('ok'), tid, pstr, fb.string('revise'), zi, zi, zi, zi)
    fb.op('Null', dst=res)
    fb.op('JAlways', offset='end')
    # Atomic replacement: temporarily mask `tgt` while validating/admitting replacement under `did`
    fb.label('do_repl')
    rk = fb.get(repl, 'kind')
    fb.op('Mov', dst=res, src=fb.string('unsupported'))
    fb.op('JNotEq', a=_typeof(fb, b, rk), b=b.const('i32', T_CLASS), offset='rej')
    u2 = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=u2)
    b.put(u2, 'decisionId', did)
    b.put(u2, 'revision', rev)
    b.put(u2, 'policyRev', pol)
    b.put(u2, 'expectedRev', exrev)
    b.put(u2, 'action', repl)
    rwhy = fb.reg(string)
    fb.op('Mov', dst=rwhy, src=fb.string('unsupported'))
    b.put(tgt, 'live', zi)
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('seekTruce'), rk), b=zi, offset='try_kp')
    fb.op('Call4', dst=rwhy, fun=helpers['cmd_seekTruce'], arg0=0, arg1=1, arg2=fb.dyn(u2), arg3=3)
    fb.op('JAlways', offset='repl_chk')
    fb.label('try_kp')
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('keepPeace'), rk), b=zi, offset='repl_chk')
    fb.op('Call4', dst=rwhy, fun=helpers['cmd_keepPeace'], arg0=0, arg1=1, arg2=fb.dyn(u2), arg3=3)
    fb.label('repl_chk')
    fb.op('JNull', reg=rwhy, offset='repl_ok_fin')
    # Replacement failed: restore original pending instruction untouched
    b.put(tgt, 'live', one)
    fb.op('Mov', dst=res, src=rwhy)
    fb.op('JAlways', offset='rej')
    fb.label('repl_ok_fin')
    new_c = b.call('haxe.ds.StringMap.get', did_map, b.call('$Std.string', fb.dyn(did)))
    fb.op('JNull', reg=new_c, offset='repl_fin_c')
    b.put(new_c, 'tfp', tfp)
    fb.label('repl_fin_c')
    b.put(tgt, 'st', fb.string('cancelled'))
    _drop_live(fb, b, cx, 0)
    _log_rec(fb, b, cx, helpers, 0, tgt, fb.string('cancelled'), fb.string('replaced'), did, zi)
    fb.op('Null', dst=res)
    fb.op('JAlways', offset='end')
    fb.label('rej')
    _log_pcmd(fb, b, cx, helpers, 0, did, rev, pol, fb.string('reviseDecision'), fb.string('rejected'),
              res, tid, pstr, fb.string('revise'), zi, zi, zi, zi)
    fb.label('end')
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=res)
    fid = fb.build()
    new_ids.add(fid)
    return fid


def build_peace_tick(cx, helpers):
    """aimod_peace_tick(mil: logic.ai.AIMilitary, dt: f64) -> void.
    Per-tick lifecycle monitor for live peace commitments (runs after `build_goals`, before diplomacy/war producers):
    - War -> Peace transition while `waiting`/`offered`/`late_pending` and `t < until`: activates protection immediately
      and clears stale war proposals/wakes before any other rule can undo it.
    - Reporting deadline `by` passed while `offered`: marks `late_pending` and still activates if accepted before `until`.
    - Opponent refusal (`T_ANS` == `'declined'`) or offer window timeout (`t - sentAt >= PD_HOLD`): marks `refused`.
    - Expiry (`t >= until`): clears stale war proposals/wakes (never replays a stale war) and marks `expired`.
    - Betrayal (`areAtWar` flips true while `active` and `t < until`): distinguishes opponent treason / opponent war /
      forced war, marks `betrayed`, and releases restraint immediately for defense."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    i32, f64, string = cx.t('i32'), cx.t('f64'), cx.t('String')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    arr = _list_arr(fb, b, cx, fac, False)
    fb.op('JNull', reg=arr, offset='end')
    n = b.field(arr, 'length')
    fb.op('JSLte', a=n, b=zi, offset='end')
    st = _state(fb, b, cx)
    t = b.field(st, 'time')
    ans_m, ansf_m = _global_map(fb, b, cx, T_ANS), _global_map(fb, b, cx, T_ANSF)
    k, lv, dirty = fb.reg(i32), fb.reg(i32), fb.reg(i32)
    un, by_f, sat, age, wgp = (fb.reg(f64) for _ in range(5))
    aw = fb.reg(cx.t('bool'))
    why_s = fb.reg(string)
    fo = fb.reg(cx.t('ent.Object'))
    fb.op('Mov', dst=fo, src=fac)
    fb.op('Mov', dst=dirty, src=zi)
    fb.op('Mov', dst=k, src=zi)
    b.loop_head('pt_lp')
    fb.op('JSGte', a=k, b=n, offset='pt_done')
    c = b.call('hl.types.ArrayObj.getDyn', arr, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=c, offset='pt_lp')
    fb.op('DynGet', dst=lv, obj=c, field=cx.s('live'))
    fb.op('JNotEq', a=lv, b=one, offset='pt_lp')
    pef = b.as_a(fb.get(c, 'pef'), 'ent.Faction', 'pt_lp')
    fb.op('DynGet', dst=un, obj=c, field=cx.s('until'))
    fb.op('DynGet', dst=by_f, obj=c, field=cx.s('by'))
    # Eliminated peer ends commitment cleanly
    fb.op('JNotNull', reg=b.call('ent.Faction.get_mainBase', pef), offset='pt_alive')
    _clear_war_records(fb, b, cx, fac, pef)
    b.put(c, 'st', fb.string('expired'))
    b.put(c, 'live', zi)
    fb.op('Mov', dst=dirty, src=one)
    _log_rec(fb, b, cx, helpers, fac, c, fb.string('expired'), fb.string('eliminated'), zi, zi)
    fb.op('JAlways', offset='pt_lp')
    fb.label('pt_alive')
    fb.op('Mov', dst=aw, src=b.call('logic.state.State.areAtWar', st, fac, pef))
    cst = fb.get(c, 'st')
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('active'), cst), b=zi, offset='pt_pend')
    # ---- Active peace commitment
    fb.op('JSLt', a=t, b=un, offset='pt_act_live')
    # Clean expiry: drop stale war proposals/wakes so expiry never replays an old war
    _clear_war_records(fb, b, cx, fac, pef)
    b.put(c, 'st', fb.string('expired'))
    b.put(c, 'live', zi)
    fb.op('Mov', dst=dirty, src=one)
    _log_rec(fb, b, cx, helpers, fac, c, fb.string('expired'), fb.string('ok'), zi, zi)
    fb.op('JAlways', offset='pt_lp')
    fb.label('pt_act_live')
    fb.op('JTrue', cond=aw, offset='pt_betray')
    # Still at peace: keep war wake records cleared so pactkeep stays clean
    for wname in ('pw0', 'pf0', 'pa0'):
        b.call('haxe.ds.ObjectMap.remove', _pair_map(fb, b, cx, wname, fac), fb.dyn(pef))
    fb.op('JAlways', offset='pt_lp')
    # ---- Betrayal: pair flipped back to War before `until`
    fb.label('pt_betray')
    fb.op('Mov', dst=why_s, src=fb.string('forced_war'))
    _has_trait(fb, b, cx, fo, 'Betrayed', 'pt_b_treason')
    fb.op('Mov', dst=wgp, src=b.call('$HDiplomacy.getRemainingWarGracePeriod', fac, pef))
    fb.op('JSLte', a=wgp, b=b.const('f64', 0), offset='pt_b_log')
    fb.op('Mov', dst=why_s, src=fb.string('opponent_war'))
    fb.op('JAlways', offset='pt_b_log')
    fb.label('pt_b_treason')
    fb.op('Mov', dst=why_s, src=fb.string('opponent_treason'))
    fb.label('pt_b_log')
    b.put(c, 'st', fb.string('betrayed'))
    b.put(c, 'live', zi)
    fb.op('Mov', dst=dirty, src=one)
    _log_rec(fb, b, cx, helpers, fac, c, fb.string('betrayed'), why_s, zi, zi)
    fb.op('JAlways', offset='pt_lp')
    # ---- Pending seekTruce commitment (waiting / offered / late_pending)
    fb.label('pt_pend')
    fb.op('JTrue', cond=aw, offset='pt_pwar')
    # War -> Peace transition!
    fb.op('JSGte', a=t, b=un, offset='pt_pexp_u')
    fb.op('Mov', dst=why_s, src=fb.string('peace_obtained'))
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('late_pending'), cst), b=zi, offset='pt_pact')
    fb.op('Mov', dst=why_s, src=fb.string('late_accepted'))
    fb.label('pt_pact')
    b.put(c, 'st', fb.string('active'))
    b.put(c, 'actAt', t)
    _clear_war_records(fb, b, cx, fac, pef)
    _log_rec(fb, b, cx, helpers, fac, c, fb.string('active'), why_s, zi, zi)
    fb.op('JAlways', offset='pt_lp')
    fb.label('pt_pexp_u')
    _clear_war_records(fb, b, cx, fac, pef)
    b.put(c, 'st', fb.string('expired'))
    b.put(c, 'live', zi)
    fb.op('Mov', dst=dirty, src=one)
    _log_rec(fb, b, cx, helpers, fac, c, fb.string('expired'), fb.string('until_passed'), zi, zi)
    fb.op('JAlways', offset='pt_lp')
    # Still at War while pending
    fb.label('pt_pwar')
    fb.op('JSGte', a=t, b=un, offset='pt_pexp_u')
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('waiting'), cst), b=zi, offset='pt_poff')
    # waiting: expire once reporting deadline `by` passes without sending
    fb.op('JSLt', a=t, b=by_f, offset='pt_lp')
    b.put(c, 'st', fb.string('expired'))
    b.put(c, 'live', zi)
    fb.op('Mov', dst=dirty, src=one)
    _log_rec(fb, b, cx, helpers, fac, c, fb.string('expired'), fb.string('by_deadline'), zi, zi)
    fb.op('JAlways', offset='pt_lp')
    # offered or late_pending: check immediate decline, PD_HOLD timeout, or `by` -> late_pending
    fb.label('pt_poff')
    af_v = b.call('haxe.ds.ObjectMap.get', ansf_m, fb.dyn(fac))
    fb.op('JNull', reg=af_v, offset='pt_chk_to')
    fb.op('JNotEq', a=af_v, b=fb.dyn(pef), offset='pt_chk_to')
    ans_v = b.call('haxe.ds.ObjectMap.get', ans_m, fb.dyn(fac))
    fb.op('JNull', reg=ans_v, offset='pt_chk_to')
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('declined'), ans_v), b=zi, offset='pt_chk_to')
    b.call('haxe.ds.ObjectMap.remove', ans_m, fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', ansf_m, fb.dyn(fac))
    b.put(c, 'st', fb.string('refused'))
    b.put(c, 'live', zi)
    fb.op('Mov', dst=dirty, src=one)
    _log_rec(fb, b, cx, helpers, fac, c, fb.string('refused'), fb.string('declined'), zi, zi)
    fb.op('JAlways', offset='pt_lp')
    fb.label('pt_chk_to')
    fb.op('DynGet', dst=sat, obj=c, field=cx.s('sentAt'))
    fb.op('Sub', dst=age, a=t, b=sat)
    fb.op('JSLt', a=age, b=b.const('f64', PD_HOLD), offset='pt_chk_late')
    b.put(c, 'st', fb.string('refused'))
    b.put(c, 'live', zi)
    fb.op('Mov', dst=dirty, src=one)
    _log_rec(fb, b, cx, helpers, fac, c, fb.string('refused'), fb.string('timeout'), zi, zi)
    fb.op('JAlways', offset='pt_lp')
    fb.label('pt_chk_late')
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('offered'), cst), b=zi, offset='pt_lp')
    fb.op('JSLt', a=t, b=by_f, offset='pt_lp')
    b.put(c, 'st', fb.string('late_pending'))
    _log_rec(fb, b, cx, helpers, fac, c, fb.string('late_pending'), fb.string('by_passed'), zi, zi)
    fb.op('JAlways', offset='pt_lp')
    fb.label('pt_done')
    fb.op('JNotEq', a=dirty, b=one, offset='end')
    _drop_live(fb, b, cx, fac)
    fb.label('end')
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=void)
    return fb.build()


def build_peace_cmd(cx, helpers, new_ids):
    """Register v4 peace command executors (`seekTruce`, `keepPeace`, `reviseDecision`) in `helpers` and build
    `aimod_peace_tick` (returned as a function id for `behave.py`'s chain)."""
    helpers['cmd_seekTruce'] = build_seek_truce_cmd(cx, helpers, new_ids)
    helpers['cmd_keepPeace'] = build_keep_peace_cmd(cx, helpers, new_ids)
    helpers['cmd_reviseDecision'] = build_revise_cmd(cx, helpers, new_ids)
    helpers['command_executors'] = (*helpers.get('command_executors', ()), 'seekTruce', 'keepPeace', 'reviseDecision')
    ptick = build_peace_tick(cx, helpers)
    new_ids.add(ptick)
    return ptick
