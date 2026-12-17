"""Roleplay policy owner (strategic step 9, first narrow action): a faction may not voluntarily start a war on a named
faction until a game time (or all match). Defense stays allowed. Design: docs/STRATEGIC-PLANS.md step 9.

The policy is a scenario key, `roleplay` (compiled into the boot like `campaignTarget`: mod.cmd_testbed ->
patch_boots -> boot.apply -> boot._ai_log -> inject.apply -> helpers['roleplay']; the boot record keeps it, so a changed
scenario re-patches):

    "roleplay": {"Atreides": [{"kind": "forbidDeclaration", "faction": "Fremen"}],
                 "Fremen":   [{"kind": "forbidDeclaration", "faction": "Atreides", "untilGameS": 2400}]}

`untilGameS` is absolute game seconds (State.time, the log field `g`; 1 day = 30 s); omitted = the whole match. The
integer part is what the log rows carry.

- `parse_roleplay` admits the policy as one unit (mod.check_roleplay refuses a scenario with a ValueError before any
  build) and returns the rules (actor, victim, until | None, rule index in the actor's list).
- `aimod_rpban(fac, victim) -> bool` (build_roleplay_ban): true when `fac`'s kind has a `forbidDeclaration` on `victim`'s
  kind that is active now. A null victim asks "does `fac` hold any active ban" (rules/ops.py vetoes vanilla's hostile
  operations with it). It reads only faction kinds and State.time, never an object id. Always emitted: with no rules it
  is `Ret false`, so a normal match changes by one function and callers need no condition.
- `aimod_rpon(fac)` (build_roleplay_on): logs one `rpon` row {f, to, until, rule} per rule of `fac`, once per faction
  (map `rpon`); rules/pairs.py calls it at the top of the first pair-decision pass, so the policy is in the log before
  the first decision. `until` is null for a whole-match rule.
The writers that call `aimod_rpban` (rules/pairs.py `war()` and the order-war closure, rules/ops.py) log `rpblk`."""
import math

from rules.common import *  # noqa: F401,F403
from rules.thresholds import _FACTION_KINDS

RULE_KINDS = {'forbidDeclaration': {'faction': str}}  # kind -> required keys; every kind may also carry `untilGameS`
MAX_RULES = 4  # per faction (the plan's provisional bound)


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


def build_roleplay_ban(cx, helpers):
    """aimod_rpban(fac, victim) -> bool (see the module doc). `victim` null: fac holds any active ban."""
    rules = _rules(helpers)
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Faction')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    if rules:
        guard = fb.try_()
        fb.op('JNull', reg=0, offset='end')
        akind = b.field(0, 'kind')
        fb.op('JNull', reg=akind, offset='end')
        t = fb.reg(cx.t('f64'))
        fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
        for i, (actor, victim, until, _) in enumerate(rules):
            nxt, hit = f'rp{i}n', f'rp{i}h'
            fb.op('JNotEq', a=b.call('String.__compare', akind, fb.dyn(fb.string(actor))), b=b.const('i32', 0), offset=nxt)
            if until is not None:
                fb.op('JSGte', a=t, b=_ratio(fb, b, until), offset=nxt)  # expired
            fb.op('JNull', reg=1, offset=hit)  # null victim: any active ban
            vkind = b.field(1, 'kind')
            fb.op('JNull', reg=vkind, offset=nxt)
            fb.op('JNotEq', a=b.call('String.__compare', vkind, fb.dyn(fb.string(victim))), b=b.const('i32', 0), offset=nxt)
            fb.label(hit)
            fb.op('Bool', dst=res, value=True)
            fb.op('JAlways', offset='end')
            fb.label(nxt)
        fb.label('end')
        fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def build_roleplay_on(cx, helpers):
    """aimod_rpon(fac): log the policy's rules of `fac` once per faction (map `rpon`)."""
    rules = _rules(helpers)
    fb = FB(cx, [cx.t('ent.Faction')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    if rules:
        guard = fb.try_()
        fb.op('JNull', reg=0, offset='end')
        akind = b.field(0, 'kind')
        fb.op('JNull', reg=akind, offset='end')
        done = _global_map(fb, b, cx, 'rpon')
        fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', done, fb.dyn(0)), offset='end')
        b.call('haxe.ds.ObjectMap.set', done, fb.dyn(0), fb.dyn(akind))
        for i, (actor, victim, until, idx) in enumerate(rules):
            nxt = f'rp{i}n'
            fb.op('JNotEq', a=b.call('String.__compare', akind, fb.dyn(fb.string(actor))), b=b.const('i32', 0), offset=nxt)
            if until is None:
                u = fb.reg(cx.t('dyn'))
                fb.op('Null', dst=u)
            else:
                u = b.const('i32', int(until))
            _log_ev(fb, b, cx, helpers, 'rpon', [('f', fb.get(0, 'kind')), ('to', victim), ('until', u),
                                                 ('rule', b.const('i32', idx))])
            fb.label(nxt)
        fb.label('end')
        fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
