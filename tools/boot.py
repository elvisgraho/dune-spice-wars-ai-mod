"""HashLink bytecode (hlboot*.dat) inspection and patching via crashlink.

Patches locate code by function name + expected instruction pattern (never raw offsets),
then re-serialize, re-parse and confirm only the intended bytes changed.
"""
import gc
from pathlib import Path

from crashlink import Bytecode


def load(path):
    # a released build (~1.1 GB) sits in reference cycles until a full collection, which a process rarely runs on its
    # own: free it before parsing another (tests build up to 2 at once; without this one test module held 3)
    gc.collect()
    return Bytecode.from_path(str(path))


_PRISTINE = {}


def pristine(path):
    """Process-local cache of an unbuilt boot parse, keyed by resolved path string.

    Read-only callers (e.g. `test_mod_callers`) and isolated helper tests (`campaign_probe.pristine`) share one
    ~10 s / ~1.1 GB parse per process. Full in-place builds (`apply`, `Probe.__init__`) must still call `load(path)`.
    """
    key = str(Path(path).resolve())
    if key not in _PRISTINE:
        try:
            _PRISTINE[key] = load(path)
        except Exception as e:
            _PRISTINE[key] = e
    val = _PRISTINE[key]
    if isinstance(val, Exception):
        raise val
    return val


def func_by_name(code, name):
    hits = [f for f in code.functions if _name(code, f) == name]
    if len(hits) != 1:
        raise ValueError(f'expected one function {name}, found {len(hits)}')
    return hits[0]


def _name(code, f):
    try:
        return code.full_func_name(f)
    except Exception:
        return '<none>'


def field_name(code, func, reg, index):
    t = code.types[func.regs[reg].value]
    return t.definition.fields[index].name.resolve(code)


def _admin_always_on(code):
    """Main.initPrefs forces `prefs.isAdmin = false` after loading prefs. Make it `true`.

    Admin unlocks the dev console command set and the hotkey macros (Menu/Game.adminKeys).
    """
    f = func_by_name(code, '$Main.initPrefs')
    load_fn = func_by_name(code, 'hxd.$Save.load').findex.value
    ops = f.ops
    start = next(i for i, op in enumerate(ops) if op.df.get('fun') is not None and op.df['fun'].value == load_fn)
    for i in range(start, len(ops) - 1):
        a, b = ops[i], ops[i + 1]
        if (a.op == 'Bool' and b.op == 'SetField' and b.df['src'].value == a.df['dst'].value
                and field_name(code, f, b.df['obj'].value, b.df['field'].value) == 'isAdmin'):
            state = a.df['value'].value
            return a.df['value'], state
    raise ValueError('isAdmin reset not found in Main.initPrefs')


# Value flips: id -> (locator returning (slot, current), original value, patched value)
FLIPS = {
    'admin-always-on': (_admin_always_on, False, True),
}


def _ai_log(code, wormtest=None, campaign_target=None, optest=None, roleplay=None):
    """wormtest: the active scenario's `wormTest` (rules/wormtest.py); None emits no worm-test rule.
    optest: its `opTest` (rules/optest.py); None emits no op-zone test rule.
    campaign_target: its `campaignTarget` (rules/bkcamp/muster.py); None leaves the campaign's village choice as is.
    roleplay: its `roleplay` (rules/roleplay.py); None / empty emits a ban table that is always false."""
    import json
    import inject
    cfg = json.loads((Path(__file__).resolve().parents[1] / 'testbed' / 'ailog.json').read_text())
    micro_repeats = cfg.get('micro_repeats', False)
    if not isinstance(micro_repeats, bool):
        raise ValueError('ailog.json micro_repeats must be true or false')
    return inject.apply(code, cfg.get('trace', []), cfg.get('trace_per_caller', []), micro_repeats=micro_repeats,
                        wormtest=wormtest, campaign_target=campaign_target, optest=optest, roleplay=roleplay)


ALLOWABLE_VICTORIES = ('Hegemony', 'Political', 'Economy')  # a boosted Hegemony (late / raze L macro) ends the match at once


def enum_singletons(code, enum_name):
    """(enum type index, {constructor name: global}): the one object the game holds for each argument-less constructor of
    `enum_name` (the globals are filled in one static init from `Int k; GetArray; SafeCast; SetGlobal`, k = the
    constructor index; only globals of that enum type count). The game compares such enums by reference (e.g.
    `Game.isVictoryAvailable` over `blockedVictories`), so injected code must read this global: a `MakeEnum` of the same
    constructor is another object and never equals it."""
    names, etype = {}, None
    for ti, t in enumerate(code.types):
        d = getattr(t, 'definition', None)
        try:
            if d is not None and d.name.resolve(code) == enum_name:
                names = {i: c.name.resolve(code) for i, c in enumerate(d.constructs)}
                etype = ti
        except Exception:
            continue
    if not names:
        raise ValueError(f'enum {enum_name} not found')
    by_name = {}
    for g in code.functions:
        for i, op in enumerate(g.ops):
            if op.op == 'SetGlobal' and i >= 3 and g.ops[i - 3].op == 'Int' \
                    and code.global_types[op.df['global'].value].value == etype:
                k = code.ints[g.ops[i - 3].df['ptr'].value]
                nm = names.get(getattr(k, 'value', k))
                if nm is not None:
                    by_name.setdefault(nm, op.df['global'].value)
    return etype, by_name


def _new_game_closure(code):
    """The `allFactionsNewGame` console closure: the one function that sets `gameplay.blockedVictories`."""
    field = next(i for i, s in enumerate(code.strings.value) if s == 'blockedVictories')
    hits = [f for f in code.functions
            if any(op.op == 'DynSet' and op.df['field'].value == field for op in f.ops)]
    if len(hits) != 1:
        raise ValueError(f'allFactionsNewGame: expected one function setting blockedVictories, found {len(hits)}')
    return hits[0]


def _blocked_victory_slot(code, name):
    """(function, op index of the `name` slot, filler global) in the `allFactionsNewGame` console closure: it builds
    `gameplay.blockedVictories = [Hegemony, Political, Economy]` from three `GetGlobal` + `SetArray` ops, one global per
    EndReason constructor (`enum_singletons`). Names are resolved through the static init, never by global number. The
    filler is the global of an EndReason constructor that is none of the three (a
    victory name nobody blocks), so any set of the three slots can be patched in any order."""
    try:
        etype, by_name = enum_singletons(code, 'logic.state.EndReason')
    except ValueError:
        raise ValueError('allow-victory: enum logic.state.EndReason not found')
    f = _new_game_closure(code)
    three = ('Hegemony', 'Political', 'Economy')
    if any(n not in by_name for n in three):
        raise ValueError(f'allow-victory: EndReason globals found for {sorted(by_name)}')
    filler = next((g for n, g in by_name.items() if n not in three), None)
    if filler is None:
        raise ValueError('allow-victory: no EndReason constructor outside Hegemony / Political / Economy to read instead')
    slots = [i for i, op in enumerate(f.ops) if op.op == 'GetGlobal' and i + 2 < len(f.ops) and f.ops[i + 2].op == 'SetArray'
             and code.global_types[op.df['global'].value].value == etype]
    if len(slots) != 3:
        raise ValueError(f'allow-victory: blockedVictories has {len(slots)} slots, expected 3')
    mine = [i for i in slots if f.ops[i].df['global'].value == by_name[name]]
    if len(mine) != 1:
        raise ValueError(f'allow-victory: slot of {name} not found (already allowed?)')
    return f, mine[0], filler


def _allow_victory(name):
    """Testbed only (scenario `allowVictories`): `allFactionsNewGame` blocks Hegemony, Political and Economy, so a match
    never ends by them. The array keeps its length: the slot of `name` reads another EndReason constructor instead
    (one that is not a victory), so `Game.isVictoryAvailable(name)` is true and nothing else changes."""
    def patch(code, wormtest=None, campaign_target=None, optest=None, roleplay=None):
        f, slot, filler = _blocked_victory_slot(code, name)
        f.ops[slot].df['global'].value = filler
        return {'slot': slot, 'now': filler}
    return patch


AI_DIFFICULTIES = ('Easy', 'Normal', 'Hard', 'Insane')  # player `ai.difficulty` 0-3 (menu labels Easy / Hard / Insane; data 2 Hard, 3 Insane)


def _ai_difficulty(name):
    """Testbed only (scenario `aiDifficulty`): `allFactionsNewGame` gives every AI seat `ai: {difficulty: 3}` (Insane), one
    `Int` -> `ToDyn` -> `DynSet difficulty` in its player loop. The `Int` reads the int-table entry of the named level instead,
    so the AI seats get that level's start bonus (`faction.startResourcesByDifficulty`: Hard +500 Solari +200 Plascrete,
    Insane +1000 / +400, none below Hard) and read that level's per-difficulty `AI_*` constants."""
    want = AI_DIFFICULTIES.index(name)

    def patch(code, wormtest=None, campaign_target=None, optest=None, roleplay=None):
        f = _new_game_closure(code)
        fields = {i for i, s in enumerate(code.strings.value) if s == 'difficulty'}
        sets = [i for i, op in enumerate(f.ops) if op.op == 'DynSet' and op.df['field'].value in fields]
        if len(sets) != 1:
            raise ValueError(f'ai-difficulty: expected one DynSet difficulty in allFactionsNewGame, found {len(sets)}')
        src = f.ops[sets[0]].df['src'].value
        todyn = [k for k in range(sets[0]) if f.ops[k].op == 'ToDyn' and f.ops[k].df['dst'].value == src]
        if not todyn:
            raise ValueError('ai-difficulty: no ToDyn writes the difficulty value')
        reg = f.ops[todyn[-1]].df['src'].value
        load = [k for k in range(todyn[-1]) if 'dst' in f.ops[k].df and f.ops[k].df['dst'].value == reg]
        ints = [getattr(v, 'value', v) for v in code.ints]
        if not load or f.ops[load[-1]].op != 'Int' or ints[f.ops[load[-1]].df['ptr'].value] != 3:
            raise ValueError('ai-difficulty: the difficulty is not the Int 3 (Insane) this patch expects')
        if want not in ints:
            raise ValueError(f'ai-difficulty: no int-table entry {want}')
        f.ops[load[-1]].df['ptr'].value = ints.index(want)
        return {'op': load[-1], 'level': want}
    return patch


# Structural patches: id -> fn(code, wormtest, campaign_target) -> report dict (must raise if anything isn't found)
STRUCTURAL = {
    'ai-log': _ai_log,
    **{f'allow-victory-{n}': _allow_victory(n) for n in ALLOWABLE_VICTORIES},
    **{f'ai-difficulty-{n}': _ai_difficulty(n) for n in AI_DIFFICULTIES if n != 'Insane'},
}


def apply(raw_path, patch_ids, wormtest=None, campaign_target=None, optest=None, roleplay=None):
    """Return (patched bytes, report). Raises unless every patch finds its expected original state.
    wormtest (a scenario's `wormTest`) adds the worm-test rule to `ai-log`; campaign_target (its `campaignTarget`)
    pins a faction's campaign village in it; optest (its `opTest`) adds the op-zone test rule; roleplay (its `roleplay`)
    fills the declaration-ban table (rules/roleplay.py)."""
    if (wormtest is not None or campaign_target is not None or optest is not None or roleplay is not None) \
            and 'ai-log' not in patch_ids:
        raise ValueError('wormTest, campaignTarget, opTest and roleplay need the ai-log patch')
    code = load(raw_path)
    code._aimod_write_artifacts = True
    n_funcs = len(code.functions)
    report = {}
    for pid in patch_ids:
        if pid in FLIPS:
            locate, before, after = FLIPS[pid]
            slot, current = locate(code)
            if current != before:
                raise ValueError(f'{pid}: expected original value {before}, found {current}')
            slot.value = after
            report[pid] = 'flipped'
        else:
            report[pid] = STRUCTURAL[pid](code, wormtest, campaign_target, optest, roleplay)
    out = code.serialise()
    check = Bytecode.from_bytes(out)  # must re-parse
    for pid in patch_ids:
        if pid in FLIPS and FLIPS[pid][0](check)[1] != FLIPS[pid][2]:
            raise ValueError(f'{pid}: not present after re-parse')
    if 'ai-log' in patch_ids and len(check.functions) <= n_funcs:
        raise ValueError('ai-log: no functions added')
    if not [p for p in patch_ids if p not in FLIPS]:
        original = open(raw_path, 'rb').read()
        changed = sum(x != y for x, y in zip(original, out)) + abs(len(original) - len(out))
        if changed != len(patch_ids):
            raise ValueError(f'unexpected diff size: {changed} bytes')
    return out, report


def decompile(code, findex):
    from crashlink import decomp
    from crashlink.pseudo import pseudo
    f = next((f for f in code.functions if f.findex.value == findex), None)
    if f is None:
        raise ValueError(f'no function f@{findex}')
    return pseudo(decomp.IRFunction(code, f))


def disasm(code, findex):
    from crashlink.disasm import func as dfunc
    f = next(f for f in code.functions if f.findex.value == findex)
    return dfunc(code, f)
