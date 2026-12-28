"""External goal transport, read-only (docs/TESTBED.md "Goal
transport"). It acknowledges goals, and an accepted capture goal weights its target's Annex score
(`build_goal_weight`), a high one leads the Annex choice outright (`build_goal_lead`), and an unaffordable target
holds Authority (`build_goal_hold`).

One entry in the
tick chain, `aimod_goals(mil, dt)`, polls once over all factions:

- Session (map `goalsess`: the State -> {tok, t, sz, mt}). A State seen first (a new match or a load) gets a token,
  wall-clock s '-' app ms, logged `gsess` (tok), and polls at once. Later polls wait GOAL_POLL_T game s.
- File. goalspec.GAME_PATH, relative to the game's working directory (the D4X folder: REVERSING "Goal file").
  Missing: skipped. Read only when its size or mtime (whole s) changed since the last read. Bigger than GOAL_MAX_BYTES: not read, logged
  `gfile` (why size, sz) once per version. A failed read is logged `gfile` (why read) and retried at the next poll.
  JSON that doesn't parse: `gfile` (why json); another shape than {"updates": [update, ...]}: `gfile` (why format).
- Updates, each in its own trap. An update names an AI faction by kind and carries a positive integer revision. Per
  faction and slot (map `goalrec`: Faction -> {rev, fp, lfp, st, acc} for op set / clear, map `goalrr` the same for op
  rules; the writer's revision counter is one per faction, shared by both slots, so (f, rev) names one update) its
  revisions are acknowledged as `gack` (f, rev, status, why, op, kind, tgt, exp): a new revision `accepted` or `rejected` (why: the first failed check); the same
  revision again `duplicate` (why: its first outcome) when its content (Std.string) is identical, else `rejected`
  (why changed). A repeat is logged once per content, so a file rewritten for another faction stays quiet. Only
  numbers and this module's literals are logged, never the file's strings.

Checks of a new revision, in order (why): revision <= the last accepted one (stale), a field outside UPDATE (field),
v not in ACCEPTED_VERSIONS (version; a v1 capture update stays valid), a match other than the session token (match; absent is fine), the faction isn't mod-controlled
(faction), expiresGameS not a number above game time (expires; required for set), op outside OPS (op). clear: carries
no goal (goal). set: goal is an object (goal) with fields from GOAL (field), kind in KINDS (kind), priority in
PRIORITIES (priority), targetId the __uid of a live State.villages entry the faction doesn't own (target). observedGameS isn't checked, except
after the expiry check, one absent is fine, a non-number or one more than GOAL_STALE_MAX game s
before game time is `rejected` why observed (every op; `stale` already names the revision check).
op `rules` (v 2 only, else version; no goal, else goal): baseRevision an integer >= 0 (base) and not behind the slot's
last accepted revision (stale), rules a list (rule; null, a number, an object or a String all fail), then the list goes
untouched to `aimod_rpadv` (rules/roleplay.py), which validates the elements and applies the faction's complete adviser
list; its reject `why` (`rule`, `scoped`) is the ack's, and a rejected one leaves the adviser entries as they were. A
rules update never reads or writes `goalfx`, and a capture update never touches the adviser table.
Before a record exists: an update that isn't an object (shape), an unknown faction (faction, f absent) or a revision
that isn't a positive integer (revision) is rejected on every read.

Requests (op `request`, v 3 only; one-shot, never desired state): record map `goalrq` Faction -> the slot record plus the
request in flight {rid, rv (its revision), afp (the action's Std.string), act (the parsed action), rx (expiry), ph (phase
word), rk (its rank, PHASE_RANK), busy 1 while it is in flight}. Checks of a new revision after the common ones: v 3 (set /
clear refuse v 3: version), match present (match), observedGameS present (observed), expires present and at most
REQUEST_MAX_S ahead (expires), no goal / rules (goal, rule), requestId a positive integer (request) not below the faction's
last, action an object (action) with keys from ACTION (field) and a kind in REQUEST_KINDS (kind). The SAME id again: the same
action gets status `duplicate` with the recorded phase as why and nothing runs; another action is `rejected` changed. A
new id: baseRevision exactly the slot's last accepted revision (stale), no request still in flight (busy), a kind with an
executor in this build (unsupported: `probe` plus helpers['request_executors'], see `request_kinds`). Accepted = phase
`admitted`. From there the OWNER of the kind calls `request_take` (phase `attempt`, recorded before its engine call, so the
request is never taken twice) and reports through `request_report` (`greq` rows: attempt, sent, settled, refused, failed,
blocked, expired, unknown, effect; stages only advance, an earlier stage observed late is logged `late`). Each poll
`_sweep_requests` ends what lapsed: `admitted` -> `expired` (nothing was done); taken but unreported -> `unknown` (never
run again, nothing sent is cancelled), and runs the `probe` kind (taken and settled, no game effect). A new session has
new Faction objects, so no old request survives, and a request must name the session (`match`). `gcap` (rq bit mask of
executor kinds, v highest file version) is logged with `gsess`.

Kind: capture only (a village; GOAL's targetId, one the faction doesn't already own) weights / leads / holds the Annex
scan. A target under a truce or not attackable passes here and shows as `nocand` in the weight. goalspec.KINDS lists
the kinds with an executor; any other kind is rejected (kind).

Held focus: at each poll every focus is revalidated, file change or not (`_sweep`): expired or its village gone ->
removed, `gfx` st expired / invalid (f, rev, tgt, age); its village now owned by the faction (any way: siege, treaty,
trade) -> removed, `gfx` st done. A capture goal is one-shot: losing the village later never revives it (retention is
a separate outcome).

Focus: an accepted `set` replaces the faction's focus (map `goalfx`: Faction -> {k, tgt, w, hi, exp, rev},
w from GOAL_W by priority, hi 1 for a high one), an accepted `clear` removes it. A rejected update leaves it as it was."""
from goalspec import (ACCEPTED_VERSIONS, ACTION as ACTION_KEYS, COMMAND_CAP_BITS, COMMAND_KINDS, COMMAND_VERSION, GAME_PATH,
                      GOAL, KINDS, OPS, PRIORITIES, REQUEST_KINDS, REQUEST_MAX_S, REQUEST_VERSION, RULES_VERSION, UPDATE)
# ACTION_KEYS, not ACTION: the star import below brings thresholds.ACTION (the AIOrder phase 5) and would shadow it
from rules.common import *  # noqa: F401,F403
from rules.vgate import vanilla_gate

T_INT, T_FLOAT, T_OBJECT = 1, 2, 4  # Type.ValueType indices: TNull, TInt, TFloat, TBool, TObject, ...
PHASE_RANK = {'admitted': 1, 'attempt': 2, 'sent': 3, 'settled': 4, 'refused': 4, 'failed': 4, 'blocked': 4, 'expired': 4,
              'unknown': 4, 'effect': 5}  # a request's stages; 4 ends it (rules/goals.py request_report)
PHASE_OF = {'attempt': 'attempted'}  # the record's phase word where it differs from the stage


def build_goals(cx, helpers, new_ids):
    """[aimod_goals(mil, dt)] for the tick chain (see module doc)."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    execs = request_kinds(helpers)
    cmd_handlers = command_handlers(helpers)
    guard = fb.try_()
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    t = b.field(st, 'time')
    sess = _session(fb, b, cx, helpers, st, t, execs, cmd_handlers)
    _sweep(fb, b, cx, helpers, st, t)
    _sweep_requests(fb, b, cx, helpers, st, t)
    text = _read(fb, b, cx, helpers, sess)
    ups = _parse(fb, b, cx, helpers, text)
    tok = fb.reg(cx.t('String'))
    fb.op('DynGet', dst=tok, obj=sess, field=cx.s('tok'))
    n = b.call('hl.types.ArrayDyn.get_length', ups)
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('gu')
    fb.op('JSGte', a=i, b=n, offset='end')
    u = b.call('hl.types.ArrayDyn.getDyn', ups, i)
    fb.op('Incr', dst=i)
    one = fb.try_()  # a throwing update skips to the next one
    _update(fb, b, cx, helpers, st, t, tok, u, execs, cmd_handlers)
    fb.label('gu_next')
    fb.end_try(one)
    fb.op('JAlways', offset='gu')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    new_ids.add(fid)
    return [fid]


def request_kinds(helpers):
    """The request kinds this build executes: `probe` (the hook itself) plus the kinds whose owner put its name in
    helpers['request_executors'] before build_goals ran (docs/TESTBED.md "Requests (v3)"). Any other kind is rejected
    `unsupported` at admission."""
    return tuple(k for k in REQUEST_KINDS if k == 'probe' or k in helpers.get('request_executors', ()))


def command_handlers(helpers):
    """Installed v4 command handlers in protocol order: ((kind, fn_id), ...) for each kind in COMMAND_KINDS whose
    handler was registered under helpers['cmd_' + kind] before build_goals ran (fn_id is not None)."""
    return tuple((k, fn_id) for k in COMMAND_KINDS if (fn_id := helpers.get('cmd_' + k)) is not None)


def command_kinds(helpers):
    """The v4 command kinds this build executes: each kind in COMMAND_KINDS with an installed handler under
    helpers['cmd_' + kind]."""
    return tuple(k for k, _ in command_handlers(helpers))


def command_mask(cmd_handlers):
    """Bitmask for `gcap.cmd` computed from explicit goalspec.COMMAND_CAP_BITS for selected command handlers."""
    return sum(COMMAND_CAP_BITS[k] for k, _ in cmd_handlers)


def _session(fb, b, cx, helpers, st, t, execs, cmd_handlers):
    """The poll gate: this State's session record (dyn), or a jump to 'end' while no poll is due. A new session logs
    `gsess` (tok) and `gcap` (rq: bit i set = REQUEST_KINDS[i] has an executor; cmd: bit COMMAND_CAP_BITS[k] set =
    installed handler for k; v: the highest file version read): the sidecar advertises only what `gcap` says."""
    sessions = _global_map(fb, b, cx, 'goalsess')
    sess = fb.reg(cx.t('dyn'))
    fb.op('Mov', dst=sess, src=b.call('haxe.ds.ObjectMap.get', sessions, fb.dyn(st)))
    fb.op('JNull', reg=sess, offset='gs_new')
    q = fb.reg(cx.t('f64'))
    fb.op('DynGet', dst=q, obj=sess, field=cx.s('t'))
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSLt', a=q, b=b.const('f64', 0), offset='gs_due')  # a clock that went back
    fb.op('JSLt', a=q, b=b.const('f64', GOAL_POLL_T), offset='end')
    fb.op('JAlways', offset='gs_due')
    fb.label('gs_new')
    rec = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=rec)
    tok = _token(fb, b, cx)
    b.put(rec, 'tok', tok)
    _stamp(fb, b, rec, b.const('i32', 0), b.const('f64', 0))  # no file has mtime 0: the first poll reads
    fb.op('Mov', dst=sess, src=fb.dyn(rec))
    b.call('haxe.ds.ObjectMap.set', sessions, fb.dyn(st), sess)
    _log_ev(fb, b, cx, helpers, 'gsess', [('tok', tok)])
    mask = sum(1 << i for i, k in enumerate(REQUEST_KINDS) if k in execs)
    cmask = command_mask(cmd_handlers)
    _log_ev(fb, b, cx, helpers, 'gcap', [('rq', b.const('i32', mask)), ('cmd', b.const('i32', cmask)),
                                         ('v', b.const('i32', max(ACCEPTED_VERSIONS)))])
    fb.label('gs_due')
    b.put(sess, 't', t)
    return sess


def _token(fb, b, cx):
    """Session token String: wall-clock s '-' app ms (no game RNG: a match replays the same)."""
    s, ms = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=s, a=b.call('Date.getTime', b.call('$Date.now')), b=b.const('f64', 1000))
    fb.op('Mul', dst=ms, a=b.call('$Const.get_appTime'), b=b.const('f64', 1000))
    tail = b.call('$String.__add__', fb.string('-'), b.call('$Std.string', fb.dyn(b.to_int(ms))))
    return b.call('$String.__add__', b.call('$Std.string', fb.dyn(b.to_int(s))), tail)


def _stamp(fb, b, sess, sz, mt):
    b.put(sess, 'sz', sz)
    b.put(sess, 'mt', mt)


def _read(fb, b, cx, helpers, sess):
    """The goal file's text (String) when its stamp changed since the last read, else a jump to 'end'."""
    path = fb.string(GAME_PATH)
    fb.op('JTrue', cond=b.call('sys.$FileSystem.exists', path), offset='gr_have')
    _stamp(fb, b, sess, b.const('i32', 0), b.const('f64', 0))  # written again later: read even with the old stamp
    fb.op('JAlways', offset='end')
    fb.label('gr_have')
    stat = b.call('sys.$FileSystem.stat', path)
    sz = b.cast(fb.get(stat, 'size'), 'i32')
    mt = b.call('Date.getTime', b.cast(fb.get(stat, 'mtime'), 'Date'))
    old_sz, old_mt = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    fb.op('DynGet', dst=old_sz, obj=sess, field=cx.s('sz'))
    fb.op('DynGet', dst=old_mt, obj=sess, field=cx.s('mt'))
    fb.op('JNotEq', a=sz, b=old_sz, offset='gr_new')
    fb.op('JEq', a=mt, b=old_mt, offset='end')
    fb.label('gr_new')
    limit = b.const('i32', GOAL_MAX_BYTES)
    fb.op('JSLte', a=sz, b=limit, offset='gr_small')
    _stamp(fb, b, sess, sz, mt)
    _log_ev(fb, b, cx, helpers, 'gfile', [('why', 'size'), ('sz', sz)])
    fb.op('JAlways', offset='end')
    fb.label('gr_small')
    text = fb.reg(cx.t('String'))
    fb.op('Null', dst=text)
    trap = fb.try_()  # Windows refuses a read while the writer replaces the file: retried next poll
    fb.op('Mov', dst=text, src=b.call('sys.io.$File.getContent', path))
    fb.end_try(trap)
    fb.op('JNotNull', reg=text, offset='gr_read')
    _log_ev(fb, b, cx, helpers, 'gfile', [('why', 'read'), ('sz', sz)])
    fb.op('JAlways', offset='end')
    fb.label('gr_read')
    _stamp(fb, b, sess, sz, mt)
    fb.op('JSLte', a=b.field(text, 'length'), b=limit, offset='gr_ok')  # grown between stat and read
    _log_ev(fb, b, cx, helpers, 'gfile', [('why', 'size'), ('sz', b.field(text, 'length'))])
    fb.op('JAlways', offset='end')
    fb.label('gr_ok')
    return text


def _parse(fb, b, cx, helpers, text):
    """The update list (hl.types.ArrayDyn) of {"updates": [...]}, else `gfile` and a jump to 'end'. In its own trap:
    JsonParser throws a String on bad input, the cast throws for an `updates` that isn't a list."""
    parsed, ups = fb.reg(cx.t('dyn')), fb.reg(cx.t('hl.types.ArrayDyn'))
    fb.op('Null', dst=parsed)
    fb.op('Null', dst=ups)
    trap = fb.try_()
    parser = fb.reg(cx.t('haxe.format.JsonParser'))
    fb.op('New', dst=parser)
    b.call('haxe.format.$JsonParser.__constructor__', parser, text)
    fb.op('Mov', dst=parsed, src=b.call('haxe.format.JsonParser.doParse', parser))
    fb.op('JNotEq', a=_typeof(fb, b, parsed), b=b.const('i32', T_OBJECT), offset='gp_done')
    _only_fields(fb, b, cx, parsed, ('updates',), 'gp_done')
    fb.op('Mov', dst=ups, src=b.cast(fb.get(parsed, 'updates'), 'hl.types.ArrayDyn'))
    fb.label('gp_done')
    fb.end_try(trap)
    fb.op('JNotNull', reg=ups, offset='gp_ok')
    fb.op('JNotNull', reg=parsed, offset='gp_shape')
    _log_ev(fb, b, cx, helpers, 'gfile', [('why', 'json')])
    fb.op('JAlways', offset='end')
    fb.label('gp_shape')
    _log_ev(fb, b, cx, helpers, 'gfile', [('why', 'format')])
    fb.op('JAlways', offset='end')
    fb.label('gp_ok')
    return ups


def _update(fb, b, cx, helpers, st, t, tok, u, execs, cmd_handlers):
    """Acknowledge update `u` (dyn) once (module doc); every exit goes to 'gu_next'."""
    zero = b.const('i32', 0)
    fname, revd, exp, tgt, kind, opn, ridd = (fb.reg(cx.t('dyn')) for _ in range(7))
    for r in (fname, revd, exp, tgt, kind, opn, ridd):
        fb.op('Null', dst=r)
    rarr = fb.reg(cx.t('hl.types.ArrayDyn'))  # the `rules` list once it passed the shape checks of _validate
    fb.op('Null', dst=rarr)
    status, why = fb.reg(cx.t('String')), fb.reg(cx.t('String'))
    fb.op('Mov', dst=status, src=fb.string('rejected'))
    fb.op('Mov', dst=why, src=fb.string('shape'))
    fb.op('JNotEq', a=_typeof(fb, b, u), b=b.const('i32', T_OBJECT), offset='gu_ack')
    # what an ack may echo: numbers by type and this module's literals
    rev_in, exp_in, goal = fb.get(u, 'revision'), fb.get(u, 'expiresGameS'), fb.get(u, 'goal')
    _if_type(fb, b, rev_in, (T_INT,), revd)
    _if_type(fb, b, exp_in, (T_INT, T_FLOAT), exp)
    fb.op('JNotEq', a=_typeof(fb, b, goal), b=b.const('i32', T_OBJECT), offset='gu_seen')
    _if_type(fb, b, fb.get(goal, 'targetId'), (T_INT,), tgt)
    goal_kind = fb.get(goal, 'kind')
    for name in KINDS:
        other = _uid('guk')
        fb.op('JNotEq', a=b.call('String.__compare', fb.string(name), goal_kind), b=zero, offset=other)
        fb.op('Mov', dst=kind, src=fb.dyn(fb.string(name)))
        fb.label(other)
    fb.label('gu_seen')
    _if_type(fb, b, fb.get(u, 'requestId'), (T_INT,), ridd)
    act = fb.get(u, 'action')  # a request or v4 command action: its kind literal fills `kind` like a goal's
    fb.op('JNotEq', a=_typeof(fb, b, act), b=b.const('i32', T_OBJECT), offset='gu_noact')
    for name in tuple(dict.fromkeys((*REQUEST_KINDS, *COMMAND_KINDS))):
        other = _uid('guq')
        fb.op('JNotEq', a=b.call('String.__compare', fb.string(name), fb.get(act, 'kind')), b=zero, offset=other)
        fb.op('Mov', dst=kind, src=fb.dyn(fb.string(name)))
        fb.label(other)
    fb.label('gu_noact')
    for name in OPS:  # the op as this module's literal
        other = _uid('guo')
        fb.op('JNotEq', a=b.call('String.__compare', fb.string(name), fb.get(u, 'op')), b=zero, offset=other)
        fb.op('Mov', dst=opn, src=fb.dyn(fb.string(name)))
        fb.label(other)
    fb.op('Mov', dst=why, src=fb.string('faction'))
    fac = _faction(fb, b, cx, st, fb.get(u, 'faction'), 'gu_ack')
    fb.op('Mov', dst=fname, src=fb.dyn(b.field(fac, 'kind')))
    fb.op('Mov', dst=why, src=fb.string('revision'))
    fb.op('JNull', reg=revd, offset='gu_ack')
    rev = b.cast(revd, 'i32')
    fb.op('JSLte', a=rev, b=zero, offset='gu_ack')
    fp = b.call('$Std.string', u)
    rec = fb.reg(cx.t('dyn'))  # one record per faction and slot: a rules update never touches the capture goal's
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('rules'), fb.get(u, 'op')), b=zero, offset='gu_rg')
    _record(fb, b, cx, fac, 'goalrr', rec)
    fb.op('JAlways', offset='gu_rr')
    fb.label('gu_rg')
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('request'), fb.get(u, 'op')), b=zero, offset='gu_rq')
    _record(fb, b, cx, fac, 'goalrq', rec)  # the request slot's record also holds the request in flight (see _admit)
    fb.op('JAlways', offset='gu_rr')
    fb.label('gu_rq')
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('command'), fb.get(u, 'op')), b=zero, offset='gu_rc')
    _record(fb, b, cx, fac, 'goalcmd', rec)  # v4 command slot: released immediately on admission
    fb.op('JAlways', offset='gu_rr')
    fb.label('gu_rc')
    _record(fb, b, cx, fac, 'goalrec', rec)
    fb.label('gu_rr')
    seen = fb.reg(cx.t('i32'))
    fb.op('DynGet', dst=seen, obj=rec, field=cx.s('rev'))
    fb.op('JNotEq', a=rev, b=seen, offset='gu_new')
    # the same revision again: logged once per content
    last = fb.reg(cx.t('dyn'))
    fb.op('DynGet', dst=last, obj=rec, field=cx.s('lfp'))
    fb.op('JEq', a=b.call('String.__compare', fp, last), b=zero, offset='gu_next')
    b.put(rec, 'lfp', fp)
    fb.op('Mov', dst=why, src=fb.string('changed'))
    first = fb.reg(cx.t('dyn'))
    fb.op('DynGet', dst=first, obj=rec, field=cx.s('fp'))
    fb.op('JNotEq', a=b.call('String.__compare', fp, first), b=zero, offset='gu_ack')
    fb.op('Mov', dst=status, src=fb.string('duplicate'))
    fb.op('DynGet', dst=why, obj=rec, field=cx.s('st'))
    fb.op('JAlways', offset='gu_ack')
    fb.label('gu_new')
    _validate(fb, b, cx, st, t, tok, u, fac, rec, rev, goal, exp, tgt, kind, why, rarr, act, ridd, execs, cmd_handlers)
    b.put(rec, 'rev', rev)
    b.put(rec, 'fp', fp)
    nothing = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=nothing)
    b.put(rec, 'lfp', nothing)
    fb.op('JNull', reg=why, offset='gu_pass')
    # a repeated request id with the same content is not a refusal: it gets the recorded phase and nothing runs again
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('dupreq'), why), b=zero, offset='gu_rejected')
    fb.op('Mov', dst=status, src=fb.string('duplicate'))
    fb.op('DynGet', dst=why, obj=rec, field=cx.s('ph'))
    fb.op('JAlways', offset='gu_ack')
    fb.label('gu_pass')
    _one_of(fb, b, fb.get(u, 'op'), ('rules',), 'gu_rules')
    _one_of(fb, b, fb.get(u, 'op'), ('request',), 'gu_request')
    _one_of(fb, b, fb.get(u, 'op'), ('command',), 'gu_cmd')
    fb.op('Mov', dst=status, src=fb.string('accepted'))
    b.put(rec, 'acc', rev)
    b.put(rec, 'st', status)
    _focus(fb, b, cx, u, goal, fac, rev, tgt, kind, exp)
    fb.op('JAlways', offset='gu_ack')
    fb.label('gu_request')  # admitted: the request is held until its owner takes it (request_take) or it lapses
    fb.op('Mov', dst=status, src=fb.string('accepted'))
    b.put(rec, 'acc', rev)
    b.put(rec, 'st', status)
    b.put(rec, 'rid', b.cast(ridd, 'i32'))
    b.put(rec, 'rv', rev)
    b.put(rec, 'afp', b.call('$Std.string', act))
    b.put(rec, 'act', act)
    b.put(rec, 'rx', b.cast(exp, 'f64'))
    b.put(rec, 'ph', fb.string('admitted'))
    b.put(rec, 'rk', b.const('i32', PHASE_RANK['admitted']))
    b.put(rec, 'busy', b.const('i32', 1))
    fb.op('JAlways', offset='gu_ack')
    fb.label('gu_cmd')  # v4 command: owner validates & stores durable obligation, returns null / 'dupcmd' / reject why
    fb.op('Mov', dst=why, src=fb.string('unsupported'))
    for name, fn_id in cmd_handlers:
        nx_c = _uid('guc')
        fb.op('JNotEq', a=b.call('String.__compare', fb.string(name), kind), b=zero, offset=nx_c)
        fb.op('Call4', dst=why, fun=fn_id, arg0=fac, arg1=st, arg2=u, arg3=rec)
        fb.op('JAlways', offset='gu_cmd_done')
        fb.label(nx_c)
    fb.label('gu_cmd_done')
    fb.op('JNull', reg=why, offset='gu_cmd_ok')
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('dupcmd'), fb.dyn(why)), b=zero, offset='gu_rejected')
    fb.op('Mov', dst=status, src=fb.string('duplicate'))
    fb.op('DynGet', dst=why, obj=rec, field=cx.s('ph'))
    b.put(rec, 'st', why)
    fb.op('JAlways', offset='gu_ack')
    fb.label('gu_cmd_ok')
    fb.op('Mov', dst=status, src=fb.string('accepted'))
    b.put(rec, 'acc', rev)
    b.put(rec, 'st', status)
    fb.op('JAlways', offset='gu_ack')
    fb.label('gu_rules')  # the roleplay table owns the adviser list: it answers null (applied) or its reject why
    fb.op('Call2', dst=why, fun=helpers['rpadv'], arg0=fac, arg1=rarr)
    fb.op('JNotNull', reg=why, offset='gu_rejected')
    fb.op('Mov', dst=status, src=fb.string('accepted'))
    b.put(rec, 'acc', rev)
    b.put(rec, 'st', status)
    fb.op('JAlways', offset='gu_ack')
    fb.label('gu_rejected')
    b.put(rec, 'st', why)
    fb.label('gu_ack')
    _log_ev(fb, b, cx, helpers, 'gack', [('f', fname), ('rev', revd), ('status', status), ('why', why),
                                         ('op', opn), ('kind', kind), ('tgt', tgt), ('exp', exp)])


def _validate(fb, b, cx, st, t, tok, u, fac, rec, rev, goal, exp, tgt, kind, why, rarr, act, ridd, execs, cmd_handlers):
    """why = the first failed check of a new revision (module doc), or null when it is accepted."""
    def check(name):
        fb.op('Mov', dst=why, src=fb.string(name))
    zero = b.const('i32', 0)
    acc = fb.reg(cx.t('i32'))
    fb.op('DynGet', dst=acc, obj=rec, field=cx.s('acc'))
    check('stale')
    fb.op('JSLte', a=rev, b=acc, offset='gv_no')
    check('field')
    _only_fields(fb, b, cx, u, UPDATE, 'gv_no')
    check('version')
    v = fb.get(u, 'v')
    fb.op('JNotEq', a=_typeof(fb, b, v), b=b.const('i32', T_INT), offset='gv_no')
    vn = b.cast(v, 'i32')
    for ok in ACCEPTED_VERSIONS:
        fb.op('JEq', a=vn, b=b.const('i32', ok), offset='gv_vok')
    fb.op('JAlways', offset='gv_no')
    fb.label('gv_vok')
    check('match')
    match = fb.get(u, 'match')
    fb.op('JNull', reg=match, offset='gv_match')
    fb.op('JNotEq', a=b.call('String.__compare', tok, match), b=zero, offset='gv_no')
    fb.label('gv_match')
    check('faction')
    fb.op('JFalse', cond=b.field(fac, 'isAI'), offset='gv_no')
    fb.op('JNull', reg=b.field(fac, 'aiController'), offset='gv_no')
    vanilla_gate(fb, b, fac, 'gv_no')  # one mod faction polls the file for every faction
    check('expires')
    fb.op('JNull', reg=fb.get(u, 'expiresGameS'), offset='gv_op')
    fb.op('JNull', reg=exp, offset='gv_no')
    fb.op('JSLte', a=b.cast(exp, 'f64'), b=t, offset='gv_no')
    fb.label('gv_op')
    check('observed')
    _observed_fresh(fb, b, cx, t, u)
    check('op')
    op = fb.get(u, 'op')
    _one_of(fb, b, op, ('set',), 'gv_set')
    _one_of(fb, b, op, ('clear',), 'gv_clear')
    _one_of(fb, b, op, ('rules',), 'gv_rules')
    _one_of(fb, b, op, ('request',), 'gv_request')
    _one_of(fb, b, op, ('command',), 'gv_cmd')
    fb.op('JAlways', offset='gv_no')
    fb.label('gv_cmd')  # v4 command slot (docs/LLM-STEERING.md "Minimal protocol change")
    check('version')
    fb.op('JNotEq', a=vn, b=b.const('i32', COMMAND_VERSION), offset='gv_no')
    check('match')
    fb.op('JNull', reg=match, offset='gv_no')
    check('observed')
    fb.op('JNull', reg=fb.get(u, 'observedGameS'), offset='gv_no')
    check('expires')
    fb.op('JNull', reg=exp, offset='gv_no')
    clead = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=clead, a=b.cast(exp, 'f64'), b=t)
    fb.op('JSGt', a=clead, b=b.const('f64', REQUEST_MAX_S), offset='gv_no')
    check('goal')
    fb.op('JNotNull', reg=goal, offset='gv_no')
    check('rule')
    fb.op('JNotNull', reg=fb.get(u, 'rules'), offset='gv_no')
    check('field')
    fb.op('JNotNull', reg=fb.get(u, 'requestId'), offset='gv_no')
    check('decision')
    did_v = fb.get(u, 'decisionId')
    fb.op('JNotEq', a=_typeof(fb, b, did_v), b=b.const('i32', T_INT), offset='gv_no')
    fb.op('JSLte', a=b.cast(did_v, 'i32'), b=zero, offset='gv_no')
    check('policy')
    pol_v = fb.get(u, 'policyRev')
    fb.op('JNotEq', a=_typeof(fb, b, pol_v), b=b.const('i32', T_INT), offset='gv_no')
    fb.op('JSLt', a=b.cast(pol_v, 'i32'), b=zero, offset='gv_no')
    check('expected')
    ex_v = fb.get(u, 'expectedRev')
    fb.op('JNotEq', a=_typeof(fb, b, ex_v), b=b.const('i32', T_INT), offset='gv_no')
    fb.op('JSLt', a=b.cast(ex_v, 'i32'), b=zero, offset='gv_no')
    check('stale')
    cbase = fb.get(u, 'baseRevision')
    fb.op('JNotEq', a=_typeof(fb, b, cbase), b=b.const('i32', T_INT), offset='gv_no')
    fb.op('JNotEq', a=b.cast(cbase, 'i32'), b=acc, offset='gv_no')
    check('action')
    fb.op('JNotEq', a=_typeof(fb, b, act), b=b.const('i32', T_OBJECT), offset='gv_no')
    check('kind')
    fb.op('JNull', reg=kind, offset='gv_no')
    _one_of(fb, b, kind, COMMAND_KINDS, 'gv_ckok')
    fb.op('JAlways', offset='gv_no')
    fb.label('gv_ckok')
    check('unsupported')
    for name, _ in cmd_handlers:
        fb.op('JEq', a=b.call('String.__compare', fb.string(name), kind), b=zero, offset='gv_ok')
    fb.op('JAlways', offset='gv_no')
    fb.label('gv_request')  # the v 3 one-shot (module doc "Requests")
    check('version')
    fb.op('JNotEq', a=vn, b=b.const('i32', REQUEST_VERSION), offset='gv_no')
    check('field')
    for fk in ('decisionId', 'policyRev', 'expectedRev'):
        fb.op('JNotNull', reg=fb.get(u, fk), offset='gv_no')
    check('match')  # a request must name its session: absent is not fine here
    fb.op('JNull', reg=match, offset='gv_no')
    check('observed')
    fb.op('JNull', reg=fb.get(u, 'observedGameS'), offset='gv_no')  # a number within GOAL_STALE_MAX was checked above
    check('expires')
    fb.op('JNull', reg=exp, offset='gv_no')  # a number above game time was checked above
    lead = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=lead, a=b.cast(exp, 'f64'), b=t)
    fb.op('JSGt', a=lead, b=b.const('f64', REQUEST_MAX_S), offset='gv_no')
    check('goal')
    fb.op('JNotNull', reg=goal, offset='gv_no')
    check('rule')
    fb.op('JNotNull', reg=fb.get(u, 'rules'), offset='gv_no')
    check('request')  # an id: a positive integer, not below the last one of this faction
    fb.op('JNull', reg=ridd, offset='gv_no')
    ridn, last = b.cast(ridd, 'i32'), fb.reg(cx.t('i32'))
    fb.op('JSLte', a=ridn, b=zero, offset='gv_no')
    check('action')
    fb.op('JNotEq', a=_typeof(fb, b, act), b=b.const('i32', T_OBJECT), offset='gv_no')
    check('field')
    _only_fields(fb, b, cx, act, ACTION_KEYS, 'gv_no')
    check('kind')
    fb.op('JNull', reg=kind, offset='gv_no')  # `kind` holds the action's kind only when it is a literal of REQUEST_KINDS
    _one_of(fb, b, kind, REQUEST_KINDS, 'gv_rkok')
    fb.op('JAlways', offset='gv_no')
    fb.label('gv_rkok')
    check('request')
    fb.op('DynGet', dst=last, obj=rec, field=cx.s('rid'))
    fb.op('JSLt', a=ridn, b=last, offset='gv_no')
    fb.op('JSGt', a=ridn, b=last, offset='gv_rnew')
    check('changed')  # the same id again: the same content gets its recorded phase, another content is refused
    afp, seen_afp = b.call('$Std.string', act), fb.reg(cx.t('dyn'))
    fb.op('DynGet', dst=seen_afp, obj=rec, field=cx.s('afp'))
    fb.op('JNotEq', a=b.call('String.__compare', afp, seen_afp), b=zero, offset='gv_no')
    check('dupreq')
    fb.op('JAlways', offset='gv_no')
    fb.label('gv_rnew')
    check('stale')  # the writer's view of the request slot must be exact: no revision accepted since it looked
    base = fb.get(u, 'baseRevision')
    fb.op('JNotEq', a=_typeof(fb, b, base), b=b.const('i32', T_INT), offset='gv_no')
    fb.op('JNotEq', a=b.cast(base, 'i32'), b=acc, offset='gv_no')
    check('busy')  # one request at a time per faction: a phase short of its end whose expiry has not passed
    busy, rx = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    fb.op('DynGet', dst=busy, obj=rec, field=cx.s('busy'))
    fb.op('JSLte', a=busy, b=zero, offset='gv_free')
    fb.op('DynGet', dst=rx, obj=rec, field=cx.s('rx'))
    fb.op('JSGt', a=rx, b=t, offset='gv_no')
    fb.label('gv_free')
    check('unsupported')  # no owner can execute this kind in this build
    for name in execs:
        fb.op('JEq', a=b.call('String.__compare', fb.string(name), kind), b=zero, offset='gv_ok')
    fb.op('JAlways', offset='gv_no')
    fb.label('gv_rules')  # a v2 op; the list's elements are checked by aimod_rpadv, which owns them
    check('version')
    fb.op('JNotEq', a=vn, b=b.const('i32', RULES_VERSION), offset='gv_no')
    check('field')
    for fk in ('action', 'requestId', 'decisionId', 'policyRev', 'expectedRev'):
        fb.op('JNotNull', reg=fb.get(u, fk), offset='gv_no')
    check('goal')
    fb.op('JNotNull', reg=goal, offset='gv_no')
    check('base')  # the last rules revision the writer saw accepted: an int >= 0, and not behind the game's
    base = fb.get(u, 'baseRevision')
    fb.op('JNotEq', a=_typeof(fb, b, base), b=b.const('i32', T_INT), offset='gv_no')
    fb.op('JSLt', a=b.cast(base, 'i32'), b=zero, offset='gv_no')
    check('stale')
    fb.op('JSLt', a=b.cast(base, 'i32'), b=acc, offset='gv_no')
    check('rule')
    rl = fb.get(u, 'rules')
    fb.op('JNotEq', a=_typeof(fb, b, rl), b=b.const('i32', 6), offset='gv_no')  # TClass: a list (or a String, below)
    trap = fb.try_()  # the cast throws for a String
    fb.op('Mov', dst=rarr, src=b.cast(rl, 'hl.types.ArrayDyn'))
    fb.end_try(trap)
    fb.op('JNull', reg=rarr, offset='gv_no')
    fb.op('JAlways', offset='gv_ok')
    fb.label('gv_clear')
    check('version')  # v 3 / v 4 are request / command alone
    fb.op('JEq', a=vn, b=b.const('i32', REQUEST_VERSION), offset='gv_no')
    fb.op('JEq', a=vn, b=b.const('i32', COMMAND_VERSION), offset='gv_no')
    check('field')  # and only a request / command carries an action or ids
    for fk in ('action', 'requestId', 'decisionId', 'policyRev', 'expectedRev'):
        fb.op('JNotNull', reg=fb.get(u, fk), offset='gv_no')
    check('goal')
    fb.op('JNotNull', reg=goal, offset='gv_no')
    fb.op('JAlways', offset='gv_ok')
    fb.label('gv_set')
    check('version')
    fb.op('JEq', a=vn, b=b.const('i32', REQUEST_VERSION), offset='gv_no')
    fb.op('JEq', a=vn, b=b.const('i32', COMMAND_VERSION), offset='gv_no')
    check('field')
    for fk in ('action', 'requestId', 'decisionId', 'policyRev', 'expectedRev'):
        fb.op('JNotNull', reg=fb.get(u, fk), offset='gv_no')
    check('expires')
    fb.op('JNull', reg=exp, offset='gv_no')
    check('goal')
    fb.op('JNotEq', a=_typeof(fb, b, goal), b=b.const('i32', T_OBJECT), offset='gv_no')
    check('field')
    _only_fields(fb, b, cx, goal, GOAL, 'gv_no')
    check('kind')
    fb.op('JNull', reg=kind, offset='gv_no')
    check('priority')
    _one_of(fb, b, fb.get(goal, 'priority'), PRIORITIES, 'gv_prio')
    fb.op('JAlways', offset='gv_no')
    fb.label('gv_prio')
    check('target')
    fb.op('JNull', reg=tgt, offset='gv_no')
    _live_village(fb, b, cx, st, b.cast(tgt, 'i32'), 'gv_ok', 'gv_no', own=fac)
    fb.label('gv_ok')
    fb.op('Null', dst=why)
    fb.label('gv_no')


def _sweep(fb, b, cx, helpers, st, t):
    """Revalidate every held focus at each poll, whether or not the file changed (module doc "Held focus"). A focus
    whose expiry passed is removed and logged `gfx` st expired (f, rev, tgt, age = s past expiry). A targeted one
    whose village is no longer a live State.villages entry is removed and logged st invalid (age 0). The score
    weight, lead and hold already read expiry and the candidate list; this ends the record so a steerer reads the
    outcome."""
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    done, head, nxt = _uid('gsd'), _uid('gsh'), _uid('gsn')
    fb.op('JNull', reg=facs, offset=done)
    fx = _global_map(fb, b, cx, 'goalfx')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    fac = fb.reg(cx.t('ent.Faction'))
    b.loop_head(head)
    fb.op('JSGte', a=k, b=b.field(facs, 'length'), offset=done)
    fb.op('Mov', dst=fac, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, k), 'ent.Faction'))
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=fac, offset=head)
    rec = fb.reg(cx.t('dyn'))
    fb.op('Mov', dst=rec, src=b.call('haxe.ds.ObjectMap.get', fx, fb.dyn(fac)))
    fb.op('JNull', reg=rec, offset=head)
    exp, age = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    tgt, rev = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('DynGet', dst=exp, obj=rec, field=cx.s('exp'))
    fb.op('DynGet', dst=tgt, obj=rec, field=cx.s('tgt'))
    fb.op('DynGet', dst=rev, obj=rec, field=cx.s('rev'))
    live, gone = _uid('gsl'), _uid('gsg')
    fb.op('JSGt', a=exp, b=t, offset=live)
    fb.op('Sub', dst=age, a=t, b=exp)
    fb.op('JAlways', offset=gone)
    fb.label(live)
    fb.op('Mov', dst=age, src=b.const('f64', 0))
    owned = _uid('gso')
    _live_village(fb, b, cx, st, tgt, head, nxt, _uid('gsv'), own=fac, owned=owned)
    fb.label(nxt)
    b.call('haxe.ds.ObjectMap.remove', fx, fb.dyn(fac))
    _log_ev(fb, b, cx, helpers, 'gfx', [('f', fb.get(fac, 'kind')), ('st', 'invalid'), ('rev', rev), ('tgt', tgt),
                                        ('age', age)])
    fb.op('JAlways', offset=head)
    # the game's verdict: the village is ours however we got it (siege, treaty, trade). The goal ends for good: a later
    # loss of the village is the retention problem, not this goal again
    fb.label(owned)
    b.call('haxe.ds.ObjectMap.remove', fx, fb.dyn(fac))
    _log_ev(fb, b, cx, helpers, 'gfx', [('f', fb.get(fac, 'kind')), ('st', 'done'), ('rev', rev), ('tgt', tgt),
                                        ('age', age)])
    fb.op('JAlways', offset=head)
    fb.label(gone)
    b.call('haxe.ds.ObjectMap.remove', fx, fb.dyn(fac))
    _log_ev(fb, b, cx, helpers, 'gfx', [('f', fb.get(fac, 'kind')), ('st', 'expired'), ('rev', rev), ('tgt', tgt),
                                        ('age', age)])
    fb.op('JAlways', offset=head)
    fb.label(done)


def request_report(fb, b, cx, helpers, fac, rec, stage, why='ok', owner='hook', eng='', link=None, cost=None, nxt=None):
    """Report a stage of the request held in `rec` (dyn: the faction's `goalrq` record) as one `greq` row (f, rid, rev, st,
    why, owner, eng, link, cost, nx, late). THE call an executor reports through: `stage` one of goalspec.REQUEST_STAGES,
    `why` / `owner` / `eng` literals (`eng`: the engine's refusal or result, a String register is also fine), `link` an i32
    register (the offer or ballot id), `cost` an f64 register (what the engine took: committed cost), `nxt` an f64
    register (game s of the next review, 0 = none). Stages only advance (PHASE_RANK): a stage the request is already past
    (a synchronous answer observed before `sent`, a second refusal) is logged with late 1 and changes nothing, so the
    order the callbacks arrive in cannot move a request backwards. A stage of rank 4 (settled, refused, failed, blocked,
    expired, unknown) ends the request: the faction may be sent the next one. `effect` (rank 5) is logged on its own
    after settlement and never changes the record."""
    rank = PHASE_RANK[stage]
    late = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=late, src=b.const('i32', 0))
    if stage != 'effect':
        cur = fb.reg(cx.t('i32'))
        done, upd = _uid('rrd'), _uid('rru')
        fb.op('DynGet', dst=cur, obj=rec, field=cx.s('rk'))
        fb.op('JSLt', a=cur, b=b.const('i32', rank), offset=upd)
        fb.op('Mov', dst=late, src=b.const('i32', 1))
        fb.op('JAlways', offset=done)
        fb.label(upd)
        b.put(rec, 'rk', b.const('i32', rank))
        b.put(rec, 'ph', fb.string(PHASE_OF.get(stage, stage)))
        if rank >= 4:
            b.put(rec, 'busy', b.const('i32', 0))
        fb.label(done)
    rid, rv = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('DynGet', dst=rid, obj=rec, field=cx.s('rid'))
    fb.op('DynGet', dst=rv, obj=rec, field=cx.s('rv'))
    link = link if link is not None else b.const('i32', 0)
    cost = cost if cost is not None else b.const('f64', 0)
    nxt = nxt if nxt is not None else b.const('f64', 0)
    _log_ev(fb, b, cx, helpers, 'greq', [('f', fb.get(fac, 'kind')), ('rid', rid), ('rev', rv), ('st', stage), ('why', why),
                                         ('owner', owner), ('eng', eng), ('link', link), ('cost', cost), ('nx', nxt),
                                         ('late', late)])


def request_take(fb, b, cx, helpers, fac, kind, none):
    """An executor's entry: faction register `fac`'s admitted request of action kind `kind` (a REQUEST_KINDS literal), or a
    jump to label `none`. Returns (rec, act): the `goalrq` record (pass it to request_report) and the action (dyn: the
    parsed object, `kind` and the kind's fields; the executor validates its terms against the live game, never trusts
    them). The request is taken once: its phase moves to `attempt` here, BEFORE the executor calls the engine, so a trap or
    a restart after this point can only leave it `attempted` (reported `unknown` when it lapses), never run it twice.
    Jumps to `none` without taking when there is no such request, it already left `admitted`, it lapsed, or the
    faction is no longer mod-controlled AI (a human took over: reported `blocked`, why `control`)."""
    zero = b.const('i32', 0)
    rec = fb.reg(cx.t('dyn'))
    fb.op('Mov', dst=rec, src=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'goalrq'), fb.dyn(fac)))
    fb.op('JNull', reg=rec, offset=none)
    busy, rx, ph = fb.reg(cx.t('i32')), fb.reg(cx.t('f64')), fb.reg(cx.t('String'))
    fb.op('DynGet', dst=busy, obj=rec, field=cx.s('busy'))
    fb.op('JSLte', a=busy, b=zero, offset=none)
    fb.op('DynGet', dst=ph, obj=rec, field=cx.s('ph'))
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('admitted'), ph), b=zero, offset=none)
    fb.op('DynGet', dst=rx, obj=rec, field=cx.s('rx'))
    fb.op('JSLte', a=rx, b=b.field(_state(fb, b, cx), 'time'), offset=none)
    act = fb.get(rec, 'act')
    fb.op('JNull', reg=act, offset=none)
    fb.op('JNotEq', a=b.call('String.__compare', fb.string(kind), fb.get(act, 'kind')), b=zero, offset=none)
    ours, lost = _uid('rtk'), _uid('rtl')
    fb.op('JFalse', cond=b.field(fac, 'isAI'), offset=lost)
    fb.op('JNull', reg=b.field(fac, 'aiController'), offset=lost)
    vanilla_gate(fb, b, fac, lost)
    fb.op('JAlways', offset=ours)
    fb.label(lost)
    request_report(fb, b, cx, helpers, fac, rec, 'blocked', why='control')
    fb.op('JAlways', offset=none)
    fb.label(ours)
    request_report(fb, b, cx, helpers, fac, rec, 'attempt')
    return rec, act


def _sweep_requests(fb, b, cx, helpers, st, t):
    """Each poll, for every faction with a request in flight (module doc "Requests"): one past its expiry ends. An `admitted`
    one lapses (`greq` st expired: future voluntary work withdrawn, nothing was done); one an owner took (`attempted`,
    `sent`) becomes `unknown` (why lapsed): the engine call may have happened, so it is never run again and nothing
    already sent is cancelled. A live `probe` request is executed here: taken, then settled, with no game effect (the owner
    that proves the whole path)."""
    zero = b.const('i32', 0)
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    done, head, live, unk = _uid('gqd'), _uid('gqh'), _uid('gql'), _uid('gqu')
    fb.op('JNull', reg=facs, offset=done)
    rq = _global_map(fb, b, cx, 'goalrq')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    fac = fb.reg(cx.t('ent.Faction'))
    rec = fb.reg(cx.t('dyn'))
    busy, rx, ph = fb.reg(cx.t('i32')), fb.reg(cx.t('f64')), fb.reg(cx.t('String'))
    b.loop_head(head)
    fb.op('JSGte', a=k, b=b.field(facs, 'length'), offset=done)
    fb.op('Mov', dst=fac, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, k), 'ent.Faction'))
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=fac, offset=head)
    fb.op('Mov', dst=rec, src=b.call('haxe.ds.ObjectMap.get', rq, fb.dyn(fac)))
    fb.op('JNull', reg=rec, offset=head)
    fb.op('DynGet', dst=busy, obj=rec, field=cx.s('busy'))
    fb.op('JSLte', a=busy, b=zero, offset=head)
    fb.op('DynGet', dst=rx, obj=rec, field=cx.s('rx'))
    fb.op('DynGet', dst=ph, obj=rec, field=cx.s('ph'))
    fb.op('JSGt', a=rx, b=t, offset=live)
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('admitted'), ph), b=zero, offset=unk)
    request_report(fb, b, cx, helpers, fac, rec, 'expired', why='lapsed')
    fb.op('JAlways', offset=head)
    fb.label(unk)
    request_report(fb, b, cx, helpers, fac, rec, 'unknown', why='lapsed')
    fb.op('JAlways', offset=head)
    fb.label(live)
    fb.op('JNotEq', a=b.call('String.__compare', fb.string('admitted'), ph), b=zero, offset=head)
    taken, _ = request_take(fb, b, cx, helpers, fac, 'probe', head)
    request_report(fb, b, cx, helpers, fac, taken, 'settled')
    fb.op('JAlways', offset=head)
    fb.label(done)


def _observed_fresh(fb, b, cx, t, u):
    """Fall through when update `u` has no observedGameS or a number within GOAL_STALE_MAX game s
    of game time `t`; else jump to 'gv_no' (the caller set why). A non-number is as stale as an old one."""
    obs = fb.get(u, 'observedGameS')
    fresh, num = _uid('gsf'), _uid('gsn')
    fb.op('JNull', reg=obs, offset=fresh)
    ty = _typeof(fb, b, obs)
    fb.op('JEq', a=ty, b=b.const('i32', T_INT), offset=num)
    fb.op('JNotEq', a=ty, b=b.const('i32', T_FLOAT), offset='gv_no')
    fb.label(num)
    age = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=age, a=t, b=b.cast(obs, 'f64'))
    fb.op('JSGt', a=age, b=b.const('f64', GOAL_STALE_MAX), offset='gv_no')
    fb.label(fresh)


def _focus(fb, b, cx, u, goal, fac, rev, tgt, kind, exp):
    """An accepted update: `set` replaces faction `fac`'s focus, `clear` removes it (module doc)."""
    fx = _global_map(fb, b, cx, 'goalfx')
    _one_of(fb, b, fb.get(u, 'op'), ('clear',), 'gx_clear')
    rec = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=rec)
    b.put(rec, 'k', kind)
    b.put(rec, 'tgt', b.cast(tgt, 'i32'))
    b.put(rec, 'exp', b.cast(exp, 'f64'))
    b.put(rec, 'rev', rev)
    w, hi = fb.reg(cx.t('f64')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=w, src=b.const('f64', GOAL_W['high']))
    fb.op('Mov', dst=hi, src=b.const('i32', 1))
    _one_of(fb, b, fb.get(goal, 'priority'), ('high',), 'gx_w')
    fb.op('Mov', dst=w, src=b.const('f64', GOAL_W['normal']))
    fb.op('Mov', dst=hi, src=b.const('i32', 0))
    fb.label('gx_w')
    b.put(rec, 'w', w)
    b.put(rec, 'hi', hi)
    # the hold's progress clock (_hold_open): a new revision for the SAME village keeps the Authority wait history, a new
    # village starts fresh
    hs, hq, hx, ot = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=hs, src=b.const('f64', 0))
    fb.op('Mov', dst=hq, src=b.const('f64', 0))
    fb.op('Mov', dst=hx, src=b.const('i32', 0))
    old = b.call('haxe.ds.ObjectMap.get', fx, fb.dyn(fac))
    fresh = _uid('gxf')
    fb.op('JNull', reg=old, offset=fresh)
    fb.op('DynGet', dst=ot, obj=old, field=cx.s('tgt'))
    fb.op('JNotEq', a=ot, b=b.cast(tgt, 'i32'), offset=fresh)
    fb.op('DynGet', dst=hs, obj=old, field=cx.s('hs'))
    fb.op('DynGet', dst=hq, obj=old, field=cx.s('hq'))
    fb.op('DynGet', dst=hx, obj=old, field=cx.s('hx'))
    fb.label(fresh)
    b.put(rec, 'hs', hs)
    b.put(rec, 'hq', hq)
    b.put(rec, 'hx', hx)
    b.call('haxe.ds.ObjectMap.set', fx, fb.dyn(fac), fb.dyn(rec))
    fb.op('JAlways', offset='gx_done')
    fb.label('gx_clear')
    b.call('haxe.ds.ObjectMap.remove', fx, fb.dyn(fac))
    fb.label('gx_done')


def build_goal_weight(cx, helpers, new_ids):
    """aimod_goalw(structures, faction, k, scores) for annex.scoring's target scores.
    In an Annex scan of a faction whose focus is an unexpired capture goal: its target's score x the focus's w when
    the target is still among the scored candidates (`gfx` st boost: f, rev, tgt, sc0, sc). A target that isn't a
    candidate (out of reach, not listed, dropped by an earlier filter) gets nothing (`gfx` st nocand: f, rev, tgt, n
    the candidates). Each status logs at most every GOAL_LOG_T per faction. The weight never adds a candidate, so a
    goal can't make an illegal or unaffordable launch admissible. Scores unchanged on any error."""
    orig = cx.fn('logic.ai.$HScoring.structures')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, [args[0], args[1], args[2], ft.ret.value], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    zero = b.const('i32', 0)
    guard = fb.try_()
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=zero, offset='end')
    fx, tgt, rev = _capture_focus(fb, b, cx, 1, 'end')
    w = fb.reg(cx.t('f64'))
    fb.op('DynGet', dst=w, obj=fx, field=cx.s('w'))
    n = b.field(0, 'length')
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=zero)
    e = fb.reg(cx.t('ent.Entity'))
    b.loop_head('gw')
    fb.op('JSGte', a=i, b=n, offset='gw_none')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset='gw')
    fb.op('Mov', dst=e, src=s)
    fb.op('JNotEq', a=b.cast(fb.get(e, '__uid'), 'i32'), b=tgt, offset='gw')
    sc = b.call('haxe.ds.ObjectMap.get', 3, fb.dyn(e))
    fb.op('JNull', reg=sc, offset='gw_none')  # an earlier filter dropped it
    s0, s1 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=s0, src=sc)
    fb.op('JSLte', a=s0, b=b.const('f64', 0), offset='gw_none')  # invalid scores cannot break a nocand streak
    fb.op('Mul', dst=s1, a=s0, b=w)
    b.call('haxe.ds.ObjectMap.set', 3, fb.dyn(e), fb.dyn(s1))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'afncnd'), fb.dyn(1))
    _throttle(fb, b, cx, 'gfxb', 1, GOAL_LOG_T, 'end')
    _log_ev(fb, b, cx, helpers, 'gfx', [('f', fb.get(1, 'kind')), ('st', 'boost'), ('rev', rev), ('tgt', tgt),
                                        ('sc0', s0), ('sc', s1)])
    fb.op('JAlways', offset='end')
    fb.label('gw_none')
    # Wave 2B runs goalw after all hard filters (bkden, areach, pdrop): if scores has 0 valid post-filter
    # candidates (blocked scan), jump to end without logging gfx nocand or incrementing afncnd.
    fb.op('JNull', reg=3, offset='end')
    cnt = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cnt, src=zero)
    fb.op('Mov', dst=i, src=zero)
    cv_f = fb.reg(cx.t('f64'))
    f0 = b.const('f64', 0)
    b.loop_head('gw_cnt')
    fb.op('JSGte', a=i, b=n, offset='gw_cntd')
    cs = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=cs, offset='gw_cnt')
    fb.op('Mov', dst=e, src=cs)
    cv = b.call('haxe.ds.ObjectMap.get', 3, fb.dyn(e))
    fb.op('JNull', reg=cv, offset='gw_cnt')
    fb.op('SafeCast', dst=cv_f, src=cv)
    fb.op('JSLte', a=cv_f, b=f0, offset='gw_cnt')
    fb.op('Incr', dst=cnt)
    fb.op('JAlways', offset='gw_cnt')
    fb.label('gw_cntd')
    fb.op('JSLte', a=cnt, b=zero, offset='end')
    from rules.annex.focus import _active_annex, _gated
    _active_annex(fb, b, cx, 1, tgt, 'end')
    _gated(fb, b, cx, tgt, n, 'end')
    _throttle(fb, b, cx, 'gfxn', 1, GOAL_LOG_T, 'end')
    _log_ev(fb, b, cx, helpers, 'gfx', [('f', fb.get(1, 'kind')), ('st', 'nocand'), ('rev', rev), ('tgt', tgt),
                                        ('n', cnt)])
    fb.op('JNotEq', a=rev, b=zero, offset='end')
    fb.op('JSLte', a=n, b=zero, offset='end')
    ncm = _global_map(fb, b, cx, 'afncnd')
    ncv = b.call('haxe.ds.ObjectMap.get', ncm, fb.dyn(1))
    nci = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nci, src=zero)
    nc_s = _uid('gnc')
    fb.op('JNull', reg=ncv, offset=nc_s)
    fb.op('SafeCast', dst=nci, src=ncv)
    fb.label(nc_s)
    fb.op('Incr', dst=nci)
    b.call('haxe.ds.ObjectMap.set', ncm, fb.dyn(1), fb.dyn(nci))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    new_ids.add(fid)
    return fid


def build_goal_lead(cx, helpers, new_ids):
    """aimod_goallead(structures, faction, scores) -> Entity for the Annex value (rules/annex/valuation.py, after its
    rescore). A high capture goal's target that is a valid candidate (scored above 0: 0 is
    vanilla's invalid target) leads whatever its base score: when another candidate scores as much, its score goes
    to GOAL_LEAD x the best of the others. Returns the target (null: no live high goal, not a candidate, not valid)
    so the valuation fixes `best` on it before the ring hold and the top 3. `gfx` st lead (f, rev, tgt, sc0 = its
    score before, sc = after) at most every GOAL_LOG_T per faction. A normal goal never leads: it only weighs
    (`build_goal_weight`). Null on any error."""
    orig = cx.fn('logic.ai.$HScoring.structures')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, [args[0], args[1], ft.ret.value], cx.t('ent.Entity'))
    b = B(fb)
    zero = b.const('f64', 0)
    r = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=r)
    guard = fb.try_()
    fx, tgt, rev = _capture_focus(fb, b, cx, 1, 'end')
    hi = fb.reg(cx.t('i32'))
    fb.op('DynGet', dst=hi, obj=fx, field=cx.s('hi'))
    fb.op('JSLte', a=hi, b=b.const('i32', 0), offset='end')
    n = b.field(0, 'length')
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    e, o = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    s0, s1, m, q = (fb.reg(cx.t('f64')) for _ in range(4))
    b.loop_head('gl')
    fb.op('JSGte', a=i, b=n, offset='end')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset='gl')
    fb.op('Mov', dst=e, src=s)
    fb.op('JNotEq', a=b.cast(fb.get(e, '__uid'), 'i32'), b=tgt, offset='gl')
    sc = b.call('haxe.ds.ObjectMap.get', 2, fb.dyn(e))
    fb.op('JNull', reg=sc, offset='end')
    fb.op('SafeCast', dst=s0, src=sc)
    fb.op('JSLte', a=s0, b=zero, offset='end')
    fb.op('Mov', dst=m, src=zero)  # the best of the others
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('gm')
    fb.op('JSGte', a=i, b=n, offset='gm_done')
    t = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=t, offset='gm')
    fb.op('Mov', dst=o, src=t)
    fb.op('JEq', a=o, b=e, offset='gm')
    ov = b.call('haxe.ds.ObjectMap.get', 2, fb.dyn(o))
    fb.op('JNull', reg=ov, offset='gm')
    fb.op('SafeCast', dst=q, src=ov)
    fb.op('JSLte', a=q, b=m, offset='gm')
    fb.op('Mov', dst=m, src=q)
    fb.op('JAlways', offset='gm')
    fb.label('gm_done')
    fb.op('Mov', dst=r, src=e)
    fb.op('Mov', dst=s1, src=s0)
    fb.op('JSGt', a=s0, b=m, offset='gl_log')  # already ahead
    fb.op('Mul', dst=s1, a=m, b=_ratio(fb, b, GOAL_LEAD))
    b.call('haxe.ds.ObjectMap.set', 2, fb.dyn(e), fb.dyn(s1))
    fb.label('gl_log')
    _throttle(fb, b, cx, 'gfxl', 1, GOAL_LOG_T, 'end')
    _log_ev(fb, b, cx, helpers, 'gfx', [('f', fb.get(1, 'kind')), ('st', 'lead'), ('rev', rev), ('tgt', tgt),
                                        ('sc0', s0), ('sc', s1)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    fid = fb.build()
    new_ids.add(fid)
    return fid


def build_goal_hold(cx, helpers, new_ids):
    """aimod_goalhold(faction, best, missing) -> bool for the Annex value's swap (rules/annex/valuation.py `aswap`),
    Called when the faction's best Annex candidate is unaffordable (`missing`: what
    AIController.getMissingResources says it lacks, [{res, qty}] or null): true when it is the target of the
    faction's unexpired capture goal, so it stands like the pressed village and vanilla saves for it until the goal
    ends. `gfx` st wait (f, rev, tgt, need = the first missing resource, qty = how much of it) at most every
    GOAL_LOG_T per faction tells the goal's setter what blocks it. The hold ends for good once the
    missing qty has not shrunk for GOAL_HOLD_MAX game s (`_hold_open`, `gfx` st holdend). False on any error."""
    gmr = cx.fn('logic.ai.AIController.getMissingResources')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.code.types[gmr.type.value].definition.ret.value],
            cx.t('bool'))
    b = B(fb)
    r = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=r, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=1, offset='end')
    fx, tgt, rev = _capture_focus(fb, b, cx, 0, 'end')
    fb.op('JNotEq', a=b.cast(fb.get(1, '__uid'), 'i32'), b=tgt, offset='end')
    _hold_open(fb, b, cx, helpers, fx, tgt, rev)
    fb.op('Bool', dst=r, value=True)
    _throttle(fb, b, cx, 'gfxw', 0, GOAL_LOG_T, 'end')
    need, qty = fb.reg(cx.t('String')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=need, src=fb.string('?'))
    fb.op('Mov', dst=qty, src=b.const('f64', 0))
    fb.op('JNull', reg=2, offset='gw_log')
    fb.op('JSLte', a=b.field(2, 'length'), b=b.const('i32', 0), offset='gw_log')
    m0 = b.call('hl.types.ArrayObj.getDyn', 2, b.const('i32', 0))
    fb.op('DynGet', dst=need, obj=m0, field=cx.s('res'))
    fb.op('DynGet', dst=qty, obj=m0, field=cx.s('qty'))
    fb.label('gw_log')
    _log_ev(fb, b, cx, helpers, 'gfx', [('f', fb.get(0, 'kind')), ('st', 'wait'), ('rev', rev), ('tgt', tgt),
                                        ('need', need), ('qty', qty)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    fid = fb.build()
    new_ids.add(fid)
    return fid


def _hold_open(fb, b, cx, helpers, fx, tgt, rev):
    """Inside build_goal_hold once the best candidate is the goal's target: fall through while the
    hold may stand, else jump to 'end' (no hold, so `aswap` resumes). The focus keeps hs (game time the missing qty
    last shrank, or the hold first stood), hq (the last reading of the qty: a rise after Authority was spent elsewhere is no stall, only a qty that does not shrink for GOAL_HOLD_MAX s is) and hx (1 once ended: for good, the goal stays a score weight).
    A hold whose qty has not shrunk for GOAL_HOLD_MAX s ends and logs `gfx` st holdend (f, rev, tgt, qty, age)."""
    t = b.field(_state(fb, b, cx), 'time')
    zero, cap = b.const('f64', 0), b.const('f64', GOAL_HOLD_MAX)
    hx = fb.reg(cx.t('i32'))
    fb.op('DynGet', dst=hx, obj=fx, field=cx.s('hx'))
    fb.op('JSGt', a=hx, b=b.const('i32', 0), offset='end')
    q = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=q, src=zero)
    have = _uid('ghq')
    fb.op('JNull', reg=2, offset=have)
    fb.op('JSLte', a=b.field(2, 'length'), b=b.const('i32', 0), offset=have)
    fb.op('DynGet', dst=q, obj=b.call('hl.types.ArrayObj.getDyn', 2, b.const('i32', 0)), field=cx.s('qty'))
    fb.label(have)
    hs, hq, age = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('DynGet', dst=hs, obj=fx, field=cx.s('hs'))
    fb.op('DynGet', dst=hq, obj=fx, field=cx.s('hq'))
    run, still, stands = _uid('ghr'), _uid('ghs'), _uid('ghh')
    fb.op('JSGt', a=hs, b=zero, offset=run)
    b.put(fx, 'hs', t)
    b.put(fx, 'hq', q)
    fb.op('JAlways', offset=stands)
    fb.label(run)
    fb.op('JSGte', a=q, b=hq, offset=still)
    b.put(fx, 'hs', t)
    b.put(fx, 'hq', q)
    fb.op('JAlways', offset=stands)
    fb.label(still)
    b.put(fx, 'hq', q)   # progress is measured against the last reading, not the lowest ever: Authority spent elsewhere
    #                      raises the shortfall, and the saving that follows is progress again (match 20261216-215326)
    fb.op('Sub', dst=age, a=t, b=hs)
    fb.op('JSLt', a=age, b=cap, offset=stands)
    b.put(fx, 'hx', b.const('i32', 1))
    _log_ev(fb, b, cx, helpers, 'gfx', [('f', fb.get(0, 'kind')), ('st', 'holdend'), ('rev', rev), ('tgt', tgt),
                                        ('qty', q), ('age', age)])
    fb.op('JAlways', offset='end')
    fb.label(stands)


def _capture_focus(fb, b, cx, fac, none):
    """Faction register `fac`'s unexpired capture focus: (focus dyn, target uid i32, revision i32), else a jump to
    `none`."""
    fx = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'goalfx'), fb.dyn(fac))
    fb.op('JNull', reg=fx, offset=none)
    exp = fb.reg(cx.t('f64'))
    tgt, rev = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('DynGet', dst=exp, obj=fx, field=cx.s('exp'))
    fb.op('DynGet', dst=tgt, obj=fx, field=cx.s('tgt'))
    fb.op('DynGet', dst=rev, obj=fx, field=cx.s('rev'))
    fb.op('JSLte', a=exp, b=b.field(_state(fb, b, cx), 'time'), offset=none)
    return fx, tgt, rev


def _record(fb, b, cx, fac, name, rec):
    """Faction `fac`'s acknowledgment record of slot map `name` (`goalrec`: set / clear, `goalrr`: rules, `goalrq`: request) into dyn
    register `rec`, created as {rev 0, acc 0}: revisions start at 1."""
    recs = _global_map(fb, b, cx, name)
    have = _uid('gch')
    fb.op('Mov', dst=rec, src=b.call('haxe.ds.ObjectMap.get', recs, fb.dyn(fac)))
    fb.op('JNotNull', reg=rec, offset=have)
    new = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=new)
    b.put(new, 'rev', b.const('i32', 0))
    b.put(new, 'acc', b.const('i32', 0))
    b.put(new, 'rid', b.const('i32', 0))  # the request slot's (docs/TESTBED.md "Requests (v3)"): id, revision, expiry,
    b.put(new, 'rv', b.const('i32', 0))   # phase and its rank, 1 while a request is in flight (busy), content + fingerprint
    b.put(new, 'rk', b.const('i32', 0))
    b.put(new, 'busy', b.const('i32', 0))
    b.put(new, 'rx', b.const('f64', 0))
    nothing = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=nothing)
    for key in ('afp', 'ph', 'act'):
        b.put(new, key, nothing)
    fb.op('Mov', dst=rec, src=fb.dyn(new))
    b.call('haxe.ds.ObjectMap.set', recs, fb.dyn(fac), rec)
    fb.label(have)


def _faction(fb, b, cx, st, name, missing):
    """The ent.Faction of this match whose kind is the String `name` (dyn), else a jump to `missing`."""
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=missing)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    fac = fb.reg(cx.t('ent.Faction'))
    b.loop_head('gf_fac')
    fb.op('JSGte', a=k, b=b.field(facs, 'length'), offset=missing)
    fb.op('Mov', dst=fac, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, k), 'ent.Faction'))
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=fac, offset='gf_fac')
    fb.op('JNotEq', a=b.call('String.__compare', b.field(fac, 'kind'), name), b=b.const('i32', 0), offset='gf_fac')
    return fac


def _live_village(fb, b, cx, st, uid, yes, no, head='gv_v', own=None, owned=None):
    """Jump to `yes` when a live State.villages entry has __uid `uid` (i32), else to `no`. head: the loop label. own: a
    Faction register whose own village (its zone's owner) is `no`, or `owned` when that label is given."""
    vs = b.field(st, 'villages')
    fb.op('JNull', reg=vs, offset=no)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(head)
    fb.op('JSGte', a=k, b=b.field(vs, 'length'), offset=no)
    e = b.cast(b.call('hl.types.ArrayObj.getDyn', vs, k), 'ent.Entity')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=e, offset=head)
    fb.op('JNotEq', a=b.cast(fb.get(e, '__uid'), 'i32'), b=uid, offset=head)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', e), offset=no)
    if own is not None:
        zone = b.call('ent.Entity.get_zone', e)
        fb.op('JNull', reg=zone, offset=yes)
        fb.op('JEq', a=b.field(zone, 'owner'), b=own, offset=owned or no)
    fb.op('JAlways', offset=yes)


def _typeof(fb, b, v):
    """i32: the Type.ValueType index of dyn `v` (T_INT, T_FLOAT, T_OBJECT; 0 for null)."""
    ix = fb.reg(fb.cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=b.call('$Type.typeof', v))
    return ix


def _if_type(fb, b, v, types, dst):
    """dst = dyn `v` when its ValueType is one of `types` (dst keeps its value otherwise)."""
    ty, take, skip = _typeof(fb, b, v), _uid('git'), _uid('gis')
    for kind in types:
        fb.op('JEq', a=ty, b=b.const('i32', kind), offset=take)
    fb.op('JAlways', offset=skip)
    fb.label(take)
    fb.op('Mov', dst=dst, src=v)
    fb.label(skip)


def _one_of(fb, b, v, texts, yes):
    """Jump to `yes` when dyn `v` is a String equal to one of `texts` (String.__compare: a non-String never is)."""
    for text in texts:
        fb.op('JEq', a=b.call('String.__compare', fb.string(text), v), b=b.const('i32', 0), offset=yes)


def _only_fields(fb, b, cx, obj, allowed, bad):
    """Jump to `bad` when dyn `obj` has a field outside `allowed` (Reflect.fields)."""
    names = b.call('$Reflect.fields', obj)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    head, done = _uid('gof'), _uid('god')
    b.loop_head(head)
    fb.op('JSGte', a=k, b=b.field(names, 'length'), offset=done)
    name = b.call('hl.types.ArrayObj.getDyn', names, k)
    fb.op('Incr', dst=k)
    _one_of(fb, b, name, allowed, head)
    fb.op('JAlways', offset=bad)
    fb.label(done)
