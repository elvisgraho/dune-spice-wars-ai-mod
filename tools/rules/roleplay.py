"""Roleplay policy owner (strategic step 9, first narrow action): a faction may not voluntarily start a war on a named
faction until a game time (or all match). Defense stays allowed. Design: docs/AI-POLICY.md.

The policy is a scenario key, `roleplay` (compiled into the boot like `campaignTarget`: mod.cmd_testbed ->
patch_boots -> boot.apply -> boot._ai_log -> inject.apply -> helpers['roleplay']; the boot record keeps it, so a changed
scenario re-patches):

    "roleplay": {"Atreides": [{"kind": "forbidDeclaration", "faction": "Fremen"}],
                 "Fremen":   [{"kind": "forbidDeclaration", "faction": "Atreides", "untilGameS": 2400}]}

`untilGameS` is absolute game seconds (State.time, the log field `g`; 1 day = 30 s); omitted = the whole match. The
integer part is what the log rows carry.

- `parse_roleplay` admits the policy as one unit (mod.check_roleplay refuses a scenario with a ValueError before any
  build) and returns the rules (actor, victim, until | None, rule index in the actor's list).
- The runtime table (one owner, this module): global map `rptab`, Faction -> hl.types.ArrayObj of entry dynobjs
  {to: victim kind (String), until: game seconds (boxed f64) or null = the whole match, src: 'scn' | 'adv', off: true
  once lapsed}. `scn` entries are the scenario's rules, seeded once per faction by `aimod_rpon`; `adv` entries are the
  adviser's, replaced as a whole list by `aimod_rpadv`. Nothing else writes it.
- `aimod_rpban(fac, victim) -> bool` (build_roleplay_ban): true when `fac` holds an entry on `victim`'s kind that is
  active now (`until` null or above State.time). A null victim asks "does `fac` hold any active ban" (rules/ops.py
  vetoes vanilla's hostile operations with it). It reads the table, faction kinds and State.time, never an object id.
  Always emitted: with no scenario rules and no adviser entry the table is empty and it returns false, so callers need
  no condition. A lookup before the first pair-decision pass seeds the scenario entries on demand.
- `aimod_rpon(fac)` (build_roleplay_on): the first call per faction (map `rpon`) seeds its `scn` entries from the
  scenario constants and logs one `rpon` row {f, to, until, rule, src} per entry; every call then sweeps the
  faction's entries and logs `rpoff` {f, to, src, why: expired} once for each that lapsed (`off` set). rules/pairs.py
  calls it at the top of every pair-decision pass, so the policy is in the log before the first decision. `until` is
  null for a whole-match entry; `rule` is the index in the actor's scenario list, -1 for an adviser entry.
- `aimod_rpadv(fac: ent.Faction, list: hl.types.ArrayDyn) -> String` (build_roleplay_adv), the one entry for adviser
  lists (piece B, the goals reader). `list` is the COMPLETE list of the faction's adviser bans, the cast
  `hl.types.ArrayDyn` of a JsonParser result with no conversion (null = an empty list: all adviser bans removed); each
  element is an object {"kind": "forbidDeclaration", "faction": "<victim kind>", "untilGameS": <number > 0, optional:
  absent or null = the whole match>} and nothing else. It returns null when applied, else a reject
  `why` and changes nothing: `rule` (list over MAX_RULES, an element that is not an object, an unknown key, a `kind`
  that is missing or not forbidDeclaration, a victim
  that is not a String / the faction itself / not a faction of this match, a repeated victim, an untilGameS that is not
  a number > 0; also any trap), `scoped` (a victim that already has a `scn` entry: an adviser cannot shorten or
  remove a player restriction, and the whole list is refused). It first runs `aimod_rpon(fac)`, so the scenario
  entries exist. Applying replaces only the faction's `adv` entries: an unchanged one stays untouched and unlogged, a
  new or changed one logs `rpon` (src adv, rule -1), a dropped one logs `rpoff` why `removed` (victim gone from the
  list) or `replaced` (same victim, other `untilGameS`; the new one then logs `rpon`); an entry that had already lapsed
  logs no second `rpoff`. The caller logs its own accept / reject row.
The writers that call `aimod_rpban` (rules/pairs.py `war()` and the order-war closure, rules/ops.py) log `rpblk`; its
  `rule` comes from the scenario constants (-1 for an adviser ban), `until` from the active entry."""
import math

from rules.common import *  # noqa: F401,F403
from rules.thresholds import _FACTION_KINDS

RULE_KINDS = {'forbidDeclaration': {'faction': str}}  # kind -> required keys; every kind may also carry `untilGameS`
MAX_RULES = 4  # per faction (the plan's provisional bound; goalspec.MAX_RULES is the same number: a test checks)
RULE_KIND_ADV = 'forbidDeclaration'  # the one kind an adviser element may carry (goalspec.RULE_KINDS)


def parse_roleplay(raw, factions, vanilla=(), human=None, macros=()):
    """Scenario `roleplay` -> ((actor kind, victim kind, until game s | None, rule index), ...). Raises ValueError and
    refuses the whole policy for any bad rule. factions: the match's faction kinds; vanilla: VANILLA_FACTIONS (a vanilla
    actor cannot be enforced: the writers are vanilla's); human / macros: the humanSlot faction kind and the scenario's
    macro commands (the human actor needs `ai true`, else its declarations are the player's)."""
    if raw is None or raw == {}:
        return ()
    if not isinstance(raw, dict):
        raise ValueError(f'roleplay must be {{"<Faction>": [rule, ...]}}, got {raw!r}')
    known = [f for f in _FACTION_KINDS if f in factions]
    ai_human = any(isinstance(c, str) and c.strip() == 'ai true' for c in macros)
    out, seen = [], set()
    for actor, rules in raw.items():
        if actor not in known:
            raise ValueError(f'roleplay actor {actor!r} is not a faction of this match {list(factions)}')
        if actor in vanilla:
            raise ValueError(f'roleplay actor {actor!r} runs vanilla (VANILLA_FACTIONS): its writers cannot enforce a ban')
        if actor == human and not ai_human:
            raise ValueError(f'roleplay actor {actor!r} is the human slot without `ai true`: its declarations are the player\'s')
        if not isinstance(rules, list) or not rules:
            raise ValueError(f'roleplay.{actor} must be a non-empty list of rules, got {rules!r}')
        if len(rules) > MAX_RULES:
            raise ValueError(f'roleplay.{actor}: {len(rules)} rules, at most {MAX_RULES}')
        for i, rule in enumerate(rules):
            where = f'roleplay.{actor}[{i}]'
            if not isinstance(rule, dict):
                raise ValueError(f'{where} must be an object, got {rule!r}')
            kind = rule.get('kind')
            if kind not in RULE_KINDS:
                raise ValueError(f'{where}: unsupported kind {kind!r} (supported: {sorted(RULE_KINDS)})')
            extra = set(rule) - {'kind', 'untilGameS'} - set(RULE_KINDS[kind])
            if extra:
                raise ValueError(f'{where}: unknown keys {sorted(extra)}')
            victim = rule.get('faction')
            if victim not in known:
                raise ValueError(f'{where}: faction {victim!r} is not a faction of this match {list(factions)}')
            if victim == actor:
                raise ValueError(f'{where}: {actor} cannot ban itself')
            if (actor, victim) in seen:
                raise ValueError(f'{where}: {actor} -> {victim} is ruled twice')
            seen.add((actor, victim))
            until = rule.get('untilGameS')
            if 'untilGameS' in rule and (isinstance(until, bool) or not isinstance(until, (int, float))
                                         or not math.isfinite(until) or until <= 0):
                raise ValueError(f'{where}: untilGameS must be a finite number > 0, got {until!r}')
            out.append((actor, victim, until, i))
    return tuple(out)


def _rules(helpers):
    """The build's rules: the helpers' policy parsed against every faction kind (admission already checked the match)."""
    return parse_roleplay(helpers.get('roleplay'), _FACTION_KINDS, VANILLA_FACTIONS)


T_INT, T_FLOAT, T_OBJECT, T_CLASS = 1, 2, 4, 6  # Type.ValueType indices (as rules/goals.py): TInt, TFloat, TObject, TClass


def _arr(fb, b, cx, fac, create):
    """The faction's entry array (hl.types.ArrayObj register, null when it has none; created and stored when `create`)."""
    tab = _global_map(fb, b, cx, 'rptab')
    got = b.call('haxe.ds.ObjectMap.get', tab, fb.dyn(fac))
    arr = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=arr)
    none, have = _uid('rpa0'), _uid('rpa1')
    fb.op('JNull', reg=got, offset=none)
    fb.op('SafeCast', dst=arr, src=got)
    fb.op('JAlways', offset=have)
    fb.label(none)
    if create:
        fb.op('Mov', dst=arr, src=_new_array(fb, b, cx))
        b.call('haxe.ds.ObjectMap.set', tab, fb.dyn(fac), fb.dyn(arr))
    fb.label(have)
    return arr


def _entry(fb, b, cx, to, until, src):
    """New entry dynobj: to (String / dyn register), until (dyn register: boxed f64 or null), src a literal."""
    e = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=e)
    b.put(e, 'to', to)
    b.put(e, 'until', until)
    b.put(e, 'src', fb.string(src))
    return e


def _scan(fb, b, cx, arr, vk, src=None):
    """Dyn register: the first entry of `arr` whose `to` is the String `vk` (and `src` when given), else null."""
    out = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=out)
    head, done = _uid('rps'), _uid('rpd')
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    fb.label(head)
    fb.op('JSGte', a=i, b=b.field(arr, 'length'), offset=done)
    e = b.call('hl.types.ArrayObj.getDyn', arr, i)
    fb.op('Incr', dst=i)
    zero = b.const('i32', 0)
    fb.op('JNotEq', a=b.call('String.__compare', vk, fb.get(e, 'to')), b=zero, offset=head)
    if src is not None:
        fb.op('JNotEq', a=b.call('String.__compare', fb.string(src), fb.get(e, 'src')), b=zero, offset=head)
    fb.op('Mov', dst=out, src=e)
    fb.label(done)
    return out


def _scan_list(fb, b, cx, lst, upto, vk):
    """Dyn register: the first of the first `upto` (i32) elements of the ArrayDyn `lst` whose `faction` is `vk`, else null."""
    out = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=out)
    head, done = _uid('rpl'), _uid('rpe')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    fb.label(head)
    fb.op('JSGte', a=k, b=upto, offset=done)
    u = b.call('hl.types.ArrayDyn.getDyn', lst, k)
    fb.op('Incr', dst=k)
    fb.op('JNotEq', a=b.call('String.__compare', vk, fb.get(u, 'faction')), b=b.const('i32', 0), offset=head)
    fb.op('Mov', dst=out, src=u)
    fb.label(done)
    return out


def _log_entry(fb, b, cx, helpers, event, fac, e, rule):
    """One `rpon` row of entry `e` (dyn / dynobj register): until as an integer second, null for the whole match."""
    until = fb.get(e, 'until')
    u = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=u)
    skip = _uid('rpu')
    fb.op('JNull', reg=until, offset=skip)
    fb.op('Mov', dst=u, src=fb.dyn(b.to_int(b.cast(until, 'f64'))))
    fb.label(skip)
    _log_ev(fb, b, cx, helpers, event, [('f', fb.get(fac, 'kind')), ('to', b.cast(fb.get(e, 'to'), 'String')),
                                         ('until', u), ('rule', rule), ('src', b.cast(fb.get(e, 'src'), 'String'))])


def _log_off(fb, b, cx, helpers, fac, e, why):
    """One `rpoff` row of entry `e` (why: a literal)."""
    _log_ev(fb, b, cx, helpers, 'rpoff', [('f', fb.get(fac, 'kind')), ('to', b.cast(fb.get(e, 'to'), 'String')),
                                           ('src', b.cast(fb.get(e, 'src'), 'String')), ('why', why)])


def build_roleplay_ban(cx, helpers):
    """aimod_rpban(fac, victim) -> bool (see the module doc). `victim` null: fac holds any active ban."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Faction')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    if _rules(helpers):
        # addOrder and the operation wrappers can run before the first scheduled diplomacy pass.
        seeded = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rpon'), fb.dyn(0))
        fb.op('JNotNull', reg=seeded, offset='rp_ready')
        fb.op('Call1', dst=fb.reg(cx.t('void')), fun=helpers['rpon'], arg0=0)
        fb.label('rp_ready')
    arr = _arr(fb, b, cx, 0, False)
    fb.op('JNull', reg=arr, offset='rp_peace')
    t = b.field(_state(fb, b, cx), 'time')
    vk = fb.reg(cx.t('String'))
    fb.op('Null', dst=vk)
    fb.op('JNull', reg=1, offset='rp_scan')
    fb.op('Mov', dst=vk, src=b.field(1, 'kind'))
    fb.op('JNull', reg=vk, offset='end')
    fb.label('rp_scan')
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('rp_next')
    fb.op('JSGte', a=i, b=b.field(arr, 'length'), offset='rp_peace')
    e = b.call('hl.types.ArrayObj.getDyn', arr, i)
    fb.op('Incr', dst=i)
    until = fb.get(e, 'until')
    fb.op('JNull', reg=until, offset='rp_live')
    fb.op('JSGte', a=t, b=b.cast(until, 'f64'), offset='rp_next')  # expired
    fb.label('rp_live')
    fb.op('JNull', reg=1, offset='rp_hit')  # null victim: any active ban
    fb.op('JNotEq', a=b.call('String.__compare', vk, fb.get(e, 'to')), b=b.const('i32', 0), offset='rp_next')
    fb.label('rp_hit')
    fb.op('Bool', dst=res, value=True)
    fb.op('JAlways', offset='end')
    fb.label('rp_peace')  # unified pair-protection lookup: active peace commitments (rules/peacepledge.py)
    if 'peace_hold' in helpers:
        fb.op('Call2', dst=res, fun=helpers['peace_hold'], arg0=0, arg1=1)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def build_roleplay_on(cx, helpers):
    """aimod_rpon(fac): seed the scenario's entries of `fac` once (log `rpon`), then sweep its lapsed entries (`rpoff`)."""
    rules = _rules(helpers)
    fb = FB(cx, [cx.t('ent.Faction')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    t = b.field(_state(fb, b, cx), 'time')
    if rules:
        akind = b.field(0, 'kind')
        fb.op('JNull', reg=akind, offset='end')
        done = _global_map(fb, b, cx, 'rpon')
        fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', done, fb.dyn(0)), offset='rp_sweep')
        b.call('haxe.ds.ObjectMap.set', done, fb.dyn(0), fb.dyn(akind))
        arr = _arr(fb, b, cx, 0, True)
        for i, (actor, victim, until, idx) in enumerate(rules):
            nxt = f'rp{i}n'
            fb.op('JNotEq', a=b.call('String.__compare', akind, fb.dyn(fb.string(actor))), b=b.const('i32', 0), offset=nxt)
            if until is None:
                u = fb.reg(cx.t('dyn'))
                fb.op('Null', dst=u)
            else:
                u = fb.dyn(_ratio(fb, b, until))  # reg-rebind: the other branch of the if: only one of them runs
            e = _entry(fb, b, cx, fb.dyn(fb.string(victim)), u, 'scn')
            b.call('hl.types.ArrayObj.push', arr, fb.dyn(e))
            _log_entry(fb, b, cx, helpers, 'rpon', 0, e, b.const('i32', idx))
            fb.label(nxt)
        fb.label('rp_sweep')
    arr = _arr(fb, b, cx, 0, False)
    fb.op('JNull', reg=arr, offset='end')
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    fb.label('rp_sw')
    fb.op('JSGte', a=i, b=b.field(arr, 'length'), offset='end')
    e = b.call('hl.types.ArrayObj.getDyn', arr, i)
    fb.op('Incr', dst=i)
    until = fb.get(e, 'until')
    fb.op('JNull', reg=until, offset='rp_sw')
    fb.op('JSLt', a=t, b=b.cast(until, 'f64'), offset='rp_sw')  # still active
    fb.op('JNotNull', reg=fb.get(e, 'off'), offset='rp_sw')  # already logged
    yes = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=yes, value=True)
    b.put(e, 'off', yes)
    _log_off(fb, b, cx, helpers, 0, e, 'expired')
    fb.op('JAlways', offset='rp_sw')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def _typeof(fb, b, v):
    """i32: the Type.ValueType index of dyn `v`."""
    ix = fb.reg(fb.cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=b.call('$Type.typeof', v))
    return ix


def _only_fields(fb, b, cx, obj, allowed, bad):
    """Jump to `bad` when dyn `obj` has a field outside `allowed` (Reflect.fields)."""
    names = b.call('$Reflect.fields', obj)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    head, done = _uid('rpf'), _uid('rpg')
    fb.label(head)
    fb.op('JSGte', a=k, b=b.field(names, 'length'), offset=done)
    name = b.call('hl.types.ArrayObj.getDyn', names, k)
    fb.op('Incr', dst=k)
    for text in allowed:
        fb.op('JEq', a=b.call('String.__compare', fb.string(text), name), b=b.const('i32', 0), offset=head)
    fb.op('JAlways', offset=bad)
    fb.label(done)


def _is_faction(fb, b, cx, facs, vk, no):
    """Fall through when a faction of `facs` (ArrayObj) has the kind String `vk`, else jump to `no`."""
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    head = _uid('rpk')
    fb.label(head)
    fb.op('JSGte', a=k, b=b.field(facs, 'length'), offset=no)
    f = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, k), 'ent.Faction')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=f, offset=head)
    fb.op('JNotEq', a=b.call('String.__compare', b.field(f, 'kind'), fb.dyn(vk)), b=b.const('i32', 0), offset=head)


def build_roleplay_adv(cx, helpers):
    """aimod_rpadv(fac, list) -> String (see the module doc): null = applied, else the reject why."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('hl.types.ArrayDyn')], cx.t('String'))
    b = B(fb)
    res = fb.reg(cx.t('String'))
    fb.op('Null', dst=res)
    guard = fb.try_()
    fb.op('Mov', dst=res, src=fb.string('rule'))
    fb.op('JNull', reg=0, offset='end')
    akind = b.field(0, 'kind')
    fb.op('JNull', reg=akind, offset='end')
    void = fb.reg(cx.t('void'))
    fb.op('Call1', dst=void, fun=helpers['rpon'], arg0=0)  # the scenario's entries exist before the scoped check
    st = _state(fb, b, cx)
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='end')
    arr = _arr(fb, b, cx, 0, True)
    n = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n, src=b.const('i32', 0))
    fb.op('JNull', reg=1, offset='ra_n')
    fb.op('Mov', dst=n, src=b.call('hl.types.ArrayDyn.get_length', 1))
    fb.label('ra_n')
    fb.op('JSGt', a=n, b=b.const('i32', MAX_RULES), offset='end')
    zero = b.const('i32', 0)
    # validate the whole list first: nothing changes on a reject
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=zero)
    fb.label('ra_v')
    fb.op('JSGte', a=i, b=n, offset='ra_apply')
    u = b.call('hl.types.ArrayDyn.getDyn', 1, i)
    j = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=j, src=i)
    fb.op('Incr', dst=i)
    fb.op('Mov', dst=res, src=fb.string('rule'))
    fb.op('JNotEq', a=_typeof(fb, b, u), b=b.const('i32', T_OBJECT), offset='end')
    _only_fields(fb, b, cx, u, ('kind', 'faction', 'untilGameS'), 'end')
    kv = fb.get(u, 'kind')
    fb.op('JNotEq', a=_typeof(fb, b, kv), b=b.const('i32', T_CLASS), offset='end')
    fb.op('JNotEq', a=b.call('String.__compare', fb.string(RULE_KIND_ADV), kv), b=zero, offset='end')
    fv = fb.get(u, 'faction')
    fb.op('JNotEq', a=_typeof(fb, b, fv), b=b.const('i32', T_CLASS), offset='end')
    vk = b.cast(fv, 'String')
    fb.op('JEq', a=b.call('String.__compare', vk, fb.dyn(akind)), b=zero, offset='end')  # itself
    _is_faction(fb, b, cx, facs, vk, 'end')
    ud = fb.get(u, 'untilGameS')
    fb.op('JNull', reg=ud, offset='ra_u')
    ty = _typeof(fb, b, ud)
    fb.op('JEq', a=ty, b=b.const('i32', T_INT), offset='ra_num')
    fb.op('JEq', a=ty, b=b.const('i32', T_FLOAT), offset='ra_num')
    fb.op('JAlways', offset='end')
    fb.label('ra_num')
    fb.op('JSLte', a=b.cast(ud, 'f64'), b=b.const('f64', 0), offset='end')
    fb.label('ra_u')
    fb.op('JNotNull', reg=_scan_list(fb, b, cx, 1, j, vk), offset='end')  # a repeated victim
    fb.op('Mov', dst=res, src=fb.string('scoped'))
    fb.op('JNotNull', reg=_scan(fb, b, cx, arr, vk, 'scn'), offset='end')
    fb.op('JAlways', offset='ra_v')
    # apply: the scenario entries and the unchanged adviser entries stay, the rest is dropped or added
    fb.label('ra_apply')
    fb.op('Mov', dst=res, src=fb.string('rule'))
    nw = _new_array(fb, b, cx)
    fb.op('Mov', dst=i, src=zero)
    fb.label('ra_a')
    fb.op('JSGte', a=i, b=b.field(arr, 'length'), offset='ra_b0')
    e = b.call('hl.types.ArrayObj.getDyn', arr, i)
    fb.op('Incr', dst=i)
    fb.op('JEq', a=b.call('String.__compare', fb.string('adv'), fb.get(e, 'src')), b=zero, offset='ra_adv')
    b.call('hl.types.ArrayObj.push', nw, fb.dyn(e))  # a scenario entry
    fb.op('JAlways', offset='ra_a')
    fb.label('ra_adv')
    item = _scan_list(fb, b, cx, 1, n, b.cast(fb.get(e, 'to'), 'String'))
    fb.op('JNull', reg=item, offset='ra_removed')
    iu, eu = fb.get(item, 'untilGameS'), fb.get(e, 'until')
    fb.op('JNull', reg=iu, offset='ra_inull')
    fb.op('JNull', reg=eu, offset='ra_replaced')
    fi, fe = b.cast(iu, 'f64'), b.cast(eu, 'f64')
    fb.op('JSLt', a=fi, b=fe, offset='ra_replaced')
    fb.op('JSGt', a=fi, b=fe, offset='ra_replaced')
    fb.op('JAlways', offset='ra_keep')
    fb.label('ra_inull')
    fb.op('JNotNull', reg=eu, offset='ra_replaced')
    fb.label('ra_keep')
    b.call('hl.types.ArrayObj.push', nw, fb.dyn(e))
    fb.op('JAlways', offset='ra_a')
    for label, why in (('ra_replaced', 'replaced'), ('ra_removed', 'removed')):
        fb.label(label)
        fb.op('JNotNull', reg=fb.get(e, 'off'), offset='ra_a')  # lapsed before: `rpoff` expired was logged
        _log_off(fb, b, cx, helpers, 0, e, why)
        fb.op('JAlways', offset='ra_a')
    fb.label('ra_b0')
    fb.op('Mov', dst=i, src=zero)
    fb.label('ra_b')
    fb.op('JSGte', a=i, b=n, offset='ra_done')
    u2 = b.call('hl.types.ArrayDyn.getDyn', 1, i)
    fb.op('Incr', dst=i)
    fb.op('JNotNull', reg=_scan(fb, b, cx, nw, b.cast(fb.get(u2, 'faction'), 'String'), 'adv'), offset='ra_b')  # kept
    iu2 = fb.get(u2, 'untilGameS')
    nu = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=nu)
    fb.op('JNull', reg=iu2, offset='ra_nu')
    fb.op('Mov', dst=nu, src=fb.dyn(b.cast(iu2, 'f64')))
    fb.label('ra_nu')
    ne = _entry(fb, b, cx, fb.get(u2, 'faction'), nu, 'adv')
    b.call('hl.types.ArrayObj.push', nw, fb.dyn(ne))
    _log_entry(fb, b, cx, helpers, 'rpon', 0, ne, b.const('i32', -1))
    fb.op('JAlways', offset='ra_b')
    fb.label('ra_done')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rptab'), fb.dyn(0), fb.dyn(nw))
    fb.op('Null', dst=res)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()
