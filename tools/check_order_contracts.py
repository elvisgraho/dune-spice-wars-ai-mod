"""Enforce static order-emission and shared ownership-map contracts over tools/rules/**/*.py (<1 s, pure AST).

Contracts enforced:
  1. Patrol Choke-Point Guard:
     - All Patrol orders MUST go through `_patrol_to` in `tools/rules/commands.py`.
     - Any `MakeEnum(..., construct=PATROL)` or Patrol `addOrder` emission outside `commands.py` fails.
  2. Raw `AIOrders.addOrder` Allowlist Guard:
     - Any direct `AIOrders.addOrder` call (`b.call('logic.ai.AIOrders.addOrder', ...)` or `fb.op('Call*', ...)`
       targeting `addOrder`) outside `ALLOWED_ADD_ORDER_MODULES` fails.
  3. Critical Shared Ownership Map Governance:
     - Every `ObjectMap.set` / `map_set` / `MapSlot.set` writer to a critical cross-file ownership map
       (`tkt`, `tkp`, `bccap`, `rly`, `rlyp`, `rlyc`, `rly0`, `fmt`, `fmx`, `fmy`, `CAMP_BASE`,
       `SPARE_ARMY`, `REL_ARMY`) MUST be in that key's declared owner list.
     - Every non-TTL, non-persistent critical map MUST have at least one `ObjectMap.remove` / `clear` site.

Run from ai-mod: .venv\\Scripts\\python.exe tools\\check_order_contracts.py
"""
import ast
import dataclasses
import re
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
RULES = TOOLS / 'rules'

PATROL_OWNER = 'commands.py'

# Explicit allowlist of modules permitted to emit or wrap `logic.ai.AIOrders.addOrder` calls.
ALLOWED_ADD_ORDER_MODULES = {
    'bunker.py': 'Military/ArmySiege bunker-split emitter (build_bunker)',
    'commands.py': 'Single Patrol order choke-point emitter (_patrol_to)',
    'disc.py': 'Vanilla checkWorldEvents Discovery addOrder wrapper (build_discovery)',
    'hunt/__init__.py': 'Military/ArmyFight hunt emitter (build_hunt)',
    'ops.py': 'Vanilla tryArmyAction addOrder wrapper (build_ops_gate)',
    'opsbrain/assassin.py': 'InvestigateVillage & SendAssassin emitters (_build_inv_dispatch, build_asn_boost)',
    'orders.py': 'Vanilla Resupply addOrder wrappers (build_empty_resupply, build_noslot_resupply)',
    'raidlaunch.py': 'Military/ArmySiege raid emitter (raid_launch)',
    'strand.py': 'Vanilla checkPatrols & Investigate addOrder wrappers (build_patrol_gate, build_inv_resup_add)',
}


@dataclasses.dataclass(frozen=True)
class MapContract:
    raw_key: str
    label: str
    writers: frozenset
    lifecycle: str  # 'explicit-remove' | 'ttl' | 'rebind-overwritten'
    summary: str


# Highest-risk cross-file army/order ownership maps and their declared writers.
CRITICAL_MAPS = {
    'tkt': MapContract(
        raw_key='tkt',
        label='tkt',
        writers=frozenset({
            'bkcamp/capkeep.py', 'bkcamp/gohelper.py', 'opsbrain/celldef.py', 'pillagecost.py', 'tasks.py',
        }),
        lifecycle='explicit-remove',
        summary='army -> claim timestamp (paired with tkp; expires on CLAIM_TTL and cleared on release)',
    ),
    'tkp': MapContract(
        raw_key='tkp',
        label='tkp',
        writers=frozenset({
            'bkcamp/capkeep.py', 'bkcamp/gohelper.py', 'opsbrain/celldef.py', 'pillagecost.py', 'tasks.py',
        }),
        lifecycle='explicit-remove',
        summary='army -> claim priority (P_IDLE..P_CAPTURE; cleared on release or chain reset)',
    ),
    'bccap': MapContract(
        raw_key='bccap',
        label='bccap (CAPTURE_TARGET)',
        writers=frozenset({'bkcamp/shared.py'}),
        lifecycle='explicit-remove',
        summary='army -> capture-target village at accepted muster claim (cleared on release/handoff)',
    ),
    'rly': MapContract(
        raw_key='rly',
        label='rly',
        writers=frozenset({'rally.py'}),
        lifecycle='explicit-remove',
        summary='faction -> active rally danger structure (cleared on commit/concede/end)',
    ),
    'rlyp': MapContract(
        raw_key='rlyp',
        label='rlyp',
        writers=frozenset({'rally.py'}),
        lifecycle='explicit-remove',
        summary='faction -> active rally gather-point structure (cleared with rly)',
    ),
    'rlyc': MapContract(
        raw_key='rlyc',
        label='rlyc',
        writers=frozenset({'rally.py'}),
        lifecycle='ttl',
        summary='structure -> last rally commit timestamp (TTL-gated by RALLY_COOL)',
    ),
    'rly0': MapContract(
        raw_key='rly0',
        label='rly0',
        writers=frozenset({'rally.py'}),
        lifecycle='explicit-remove',
        summary='faction -> rally start timestamp for give-up timer (cleared with rly)',
    ),
    'fmt': MapContract(
        raw_key='fmt',
        label='fmt',
        writers=frozenset({'microflee.py'}),
        lifecycle='explicit-remove',
        summary='army -> flee-micro active timestamp (cleared on flee end or combat recruit)',
    ),
    'fmx': MapContract(
        raw_key='fmx',
        label='fmx',
        writers=frozenset({'microflee.py'}),
        lifecycle='explicit-remove',
        summary='army -> flee-micro target X coordinate (cleared with fmt)',
    ),
    'fmy': MapContract(
        raw_key='fmy',
        label='fmy',
        writers=frozenset({'microflee.py'}),
        lifecycle='explicit-remove',
        summary='army -> flee-micro target Y coordinate (cleared with fmt)',
    ),
    'bcb': MapContract(
        raw_key='bcb',
        label='CAMP_BASE (bcb)',
        writers=frozenset({'camp_march.py'}),
        lifecycle='rebind-overwritten',
        summary='faction -> bound enemy main base (persistent; validated live and overwritten on rebind)',
    ),
    'bcsa': MapContract(
        raw_key='bcsa',
        label='SPARE_ARMY (bcsa)',
        writers=frozenset({'bkcamp/muster.py', 'bkcamp/vsguard.py', 'bkcamp/vstrike.py'}),
        lifecycle='ttl',
        summary='army -> last time campaign left it unclaimed as spare (TTL-gated via _age)',
    ),
    'bcrl': MapContract(
        raw_key='bcrl',
        label='REL_ARMY (bcrl)',
        writers=frozenset({'bkcamp/muster.py'}),
        lifecycle='ttl',
        summary='army -> last time kit-wait release left it unclaimed (TTL-gated via _age)',
    ),
}

_KNOWN_KEY_CONSTS = {
    'CAPTURE_TARGET': 'bccap',
    'CAMP_BASE': 'bcb',
    'SPARE_ARMY': 'bcsa',
    'REL_ARMY': 'bcrl',
}

_SET_METHODS = frozenset({'haxe.ds.ObjectMap.set'})
_REMOVE_METHODS = frozenset({'haxe.ds.ObjectMap.remove', 'haxe.ds.ObjectMap.clear'})
_MAP_SET_HELPERS = frozenset({'map_set', '_map_set'})
_MAP_REMOVE_HELPERS = frozenset({'map_remove', '_map_remove', 'map_clear', '_map_clear', '_clear_maps'})


def _str_const(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _call_id(node):
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def _collect_str_consts(trees):
    """Collect module-level string constants across parsed rule files -> {name: raw_str}."""
    consts = dict(_KNOWN_KEY_CONSTS)
    ambiguous = set()
    for _, tree in trees:
        for st in tree.body:
            if isinstance(st, ast.Assign):
                val = _str_const(st.value)
                if val is None:
                    continue
                for target in st.targets:
                    if isinstance(target, ast.Name):
                        if target.id in consts and consts[target.id] != val:
                            ambiguous.add(target.id)
                        else:
                            consts[target.id] = val
    for name in ambiguous:
        if name not in _KNOWN_KEY_CONSTS:
            consts.pop(name, None)
    return consts


def _collect_mapslots(trees, consts):
    """Collect module-level `SLOT = MapSlot(key, ...)` bindings -> {name: raw_key}."""
    slots = {}
    for _, tree in trees:
        for st in tree.body:
            if isinstance(st, ast.Assign) and isinstance(st.value, ast.Call) and _call_id(st.value) == 'MapSlot':
                if st.value.args:
                    ks = _resolve_key(st.value.args[0], consts, {})
                    if ks:
                        for target in st.targets:
                            if isinstance(target, ast.Name):
                                slots[target.id] = ks
    return slots


_MAP_MUTATION_FAST_RE = re.compile(
    r'ObjectMap\.(?:set|remove|clear)|(?:_?map_(?:set|remove|clear))|_clear_maps|\.(?:set|remove|clear)\s*\('
)
_RAW_KEY_FAST_RE = re.compile(
    r'[\'"](?:' + '|'.join(re.escape(k) for k in sorted(CRITICAL_MAPS, key=len, reverse=True)) + r')[\'"]'
)
_CONST_DEF_RE = re.compile(r'^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*[\'"]([^\'"]+)[\'"]', re.MULTILINE)


def _may_emit_order(src):
    return 'addOrder' in src or ('MakeEnum' in src and ('PATROL' in src or 'Patrol' in src))


def _resolve_key(node, consts, loop_vars):
    """Return set of raw map-key strings that AST `node` can evaluate to."""
    s = _str_const(node)
    if s is not None:
        return {s}
    if isinstance(node, ast.Name):
        if node.id in loop_vars:
            return set(loop_vars[node.id])
        if node.id in consts:
            return {consts[node.id]}
        return set()
    if isinstance(node, ast.Attribute):
        if node.attr in consts:
            return {consts[node.attr]}
    return set()


def _extract_gmap_keys(node, consts, loop_vars):
    """If `node` is `_global_map(..., key)`, `_fac_map(..., key)`, `_gmap_id(cx, key)`, or `MapSlot(key)`."""
    if not isinstance(node, ast.Call):
        return set()
    fn = _call_id(node)
    if fn in ('_global_map', '_fac_map') and len(node.args) >= 4:
        return _resolve_key(node.args[3], consts, loop_vars)
    if fn == '_gmap_id' and len(node.args) >= 2:
        return _resolve_key(node.args[1], consts, loop_vars)
    if fn == 'MapSlot' and node.args:
        return _resolve_key(node.args[0], consts, loop_vars)
    return set()


def _extract_seq_keys(node, consts, loop_vars):
    """For a tuple/list of keys or (key, val) pairs, return (single_keys, pair_first_keys)."""
    if not isinstance(node, (ast.Tuple, ast.List)):
        return set(), set()
    singles, firsts = set(), set()
    for elt in node.elts:
        if isinstance(elt, (ast.Tuple, ast.List)) and elt.elts:
            firsts |= _resolve_key(elt.elts[0], consts, loop_vars)
        else:
            singles |= _resolve_key(elt, consts, loop_vars)
    return singles, firsts


def _is_helpers_addorder(node):
    """True for `helpers.get('addOrder', ...)` or `helpers['addOrder']`."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'get':
        if node.args and _str_const(node.args[0]) == 'addOrder':
            return True
    if isinstance(node, ast.Subscript):
        sl = node.slice
        if _str_const(sl) == 'addOrder':
            return True
    return False


def _is_cx_fn_addorder(node):
    """True for `cx.fn('logic.ai.AIOrders.addOrder')`."""
    return (
        isinstance(node, ast.Call)
        and _call_id(node) == 'fn'
        and bool(node.args)
        and _str_const(node.args[0]) == 'logic.ai.AIOrders.addOrder'
    )


def _is_addorder_fun_expr(node, add_fn_vars, add_id_vars):
    """True when a `Call*` op's `fun=` expression targets `AIOrders.addOrder`."""
    if _is_helpers_addorder(node):
        return True
    if isinstance(node, ast.Name) and node.id in add_id_vars:
        return True
    # Pattern: `add.findex.value` where `add = cx.fn('logic.ai.AIOrders.addOrder')`
    if (
        isinstance(node, ast.Attribute)
        and node.attr == 'value'
        and isinstance(node.value, ast.Attribute)
        and node.value.attr == 'findex'
        and isinstance(node.value.value, ast.Name)
        and node.value.value.id in add_fn_vars
    ):
        return True
    return False


def _is_patrol_construct(node, patrol_vars):
    """True when `MakeEnum`'s `construct` argument represents `AIOrderType.Patrol`."""
    if isinstance(node, ast.Name) and (node.id == 'PATROL' or node.id in patrol_vars):
        return True
    if isinstance(node, ast.Attribute) and node.attr == 'PATROL':
        return True
    if _str_const(node) == 'Patrol':
        return True
    return False


def _kw_value(call, name):
    for kw in call.keywords:
        if kw.arg == name:
            return kw.value
    return None


def _check_orders_in_file(rel, tree):
    """Return (patrol_violations, addorder_calls, has_patrol_chokepoint)."""
    patrol_violations = []
    addorder_calls = []  # [(rel, lineno, detail)]
    has_patrol_chokepoint = False

    def scan_fn(fn_node):
        nonlocal has_patrol_chokepoint
        add_fn_vars = set()  # vars bound to cx.fn('logic.ai.AIOrders.addOrder')
        add_id_vars = set()  # vars bound to addOrder function id (orig, callee, inner, ...)
        patrol_vars = set()  # vars bound to _enum_index(..., 'Patrol') or PATROL
        patrol_enum_regs = set()  # dst regs of MakeEnum(construct=PATROL)

        for n in ast.walk(fn_node):
            if isinstance(n, ast.Assign):
                val = n.value
                targets = [t.id for t in n.targets if isinstance(t, ast.Name)]
                if _is_cx_fn_addorder(val):
                    add_fn_vars.update(targets)
                elif _is_helpers_addorder(val):
                    add_id_vars.update(targets)
                elif (
                    isinstance(val, ast.Call)
                    and _call_id(val) == '_enum_index'
                    and any(_str_const(a) == 'Patrol' for a in val.args)
                ):
                    patrol_vars.update(targets)
                elif isinstance(val, ast.Name) and val.id == 'PATROL':
                    patrol_vars.update(targets)
                elif add_fn_vars and isinstance(val, ast.Attribute) and val.attr == 'value':
                    # e.g. `callee = site.df['fun'].value` or `inner = op.df['fun'].value` in an addOrder wrapper
                    if isinstance(val.value, ast.Subscript) and _str_const(val.value.slice) == 'fun':
                        add_id_vars.update(targets)
                    elif (
                        isinstance(val.value, ast.Attribute)
                        and val.value.attr == 'findex'
                        and isinstance(val.value.value, ast.Name)
                        and val.value.value.id in add_fn_vars
                    ):
                        add_id_vars.update(targets)

        for n in ast.walk(fn_node):
            if not isinstance(n, ast.Call):
                continue
            cname = _call_id(n)

            # Direct builder call: `b.call('logic.ai.AIOrders.addOrder', ...)`
            if cname == 'call' and n.args and _str_const(n.args[0]) == 'logic.ai.AIOrders.addOrder':
                addorder_calls.append((rel, n.lineno, "b.call('logic.ai.AIOrders.addOrder', ...)"))
                if rel != PATROL_OWNER and len(n.args) >= 3:
                    kind_arg = n.args[2]
                    if isinstance(kind_arg, ast.Name) and kind_arg.id in patrol_enum_regs:
                        patrol_violations.append((rel, n.lineno, "direct Patrol addOrder via b.call"))
                continue

            # Bytecode emitter ops: `fb.op('MakeEnum', ...)` and `fb.op('Call*', ...)`
            if cname == 'op' and n.args:
                op_name = _str_const(n.args[0])
                if op_name == 'MakeEnum':
                    construct = _kw_value(n, 'construct')
                    if construct is not None and _is_patrol_construct(construct, patrol_vars):
                        dst = _kw_value(n, 'dst')
                        if isinstance(dst, ast.Name):
                            patrol_enum_regs.add(dst.id)
                        if rel == PATROL_OWNER and fn_node.name == '_patrol_to':
                            has_patrol_chokepoint = True
                        elif rel != PATROL_OWNER:
                            patrol_violations.append((
                                rel,
                                n.lineno,
                                f"MakeEnum(construct={ast.unparse(construct)}) outside {PATROL_OWNER}",
                            ))
                elif op_name and op_name.startswith('Call'):
                    fun_arg = _kw_value(n, 'fun')
                    if fun_arg is not None and _is_addorder_fun_expr(fun_arg, add_fn_vars, add_id_vars):
                        addorder_calls.append((rel, n.lineno, f"fb.op({op_name!r}, fun={ast.unparse(fun_arg)})"))
                        if rel != PATROL_OWNER and patrol_enum_regs:
                            args_kw = _kw_value(n, 'args')
                            if args_kw is not None:
                                used_names = {
                                    nd.id for nd in ast.walk(args_kw) if isinstance(nd, ast.Name)
                                }
                                if used_names & patrol_enum_regs:
                                    patrol_violations.append((
                                        rel,
                                        n.lineno,
                                        f"direct Patrol {op_name} addOrder emission outside {PATROL_OWNER}",
                                    ))

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            scan_fn(node)

    return patrol_violations, addorder_calls, has_patrol_chokepoint


def _scan_map_ops_in_file(rel, tree, consts, mod_slots):
    """Return (writers, removers) as dicts `{raw_key: [(rel, lineno)]}` for critical keys."""
    writers = {}
    removers = {}

    def record(bucket, ks, lineno):
        for k in ks:
            if k in CRITICAL_MAPS:
                bucket.setdefault(k, []).append((rel, lineno))

    def scan_expr(node, map_vars, slot_vars, loop_vars):
        for n in ast.walk(node):
            if not isinstance(n, ast.Call):
                continue
            cname = _call_id(n)
            # 1. `b.call('haxe.ds.ObjectMap.set' | 'remove' | 'clear', map_reg, ...)`
            if cname == 'call' and len(n.args) >= 2:
                target = _str_const(n.args[0])
                if target in _SET_METHODS or target in _REMOVE_METHODS:
                    m_arg = n.args[1]
                    ks = _extract_gmap_keys(m_arg, consts, loop_vars)
                    if not ks and isinstance(m_arg, ast.Name) and m_arg.id in map_vars:
                        ks = map_vars[m_arg.id]
                    if ks:
                        record(writers if target in _SET_METHODS else removers, ks, n.lineno)
                continue
            # 2. `MapSlot.set(...)` / `MapSlot.remove(...)` / `MapSlot.clear(...)`
            if isinstance(n.func, ast.Attribute) and cname in ('set', 'remove', 'clear'):
                recv = n.func.value
                ks = set()
                if isinstance(recv, ast.Name) and recv.id in slot_vars:
                    ks = slot_vars[recv.id]
                elif isinstance(recv, ast.Attribute) and recv.attr in mod_slots:
                    ks = mod_slots[recv.attr]
                if ks:
                    record(writers if cname == 'set' else removers, ks, n.lineno)
                continue
            # 3. Direct helpers: `map_set(..., key, ...)` / `_clear_maps(fb, cx, reg, keys)`
            if cname in _MAP_SET_HELPERS or cname in _MAP_REMOVE_HELPERS:
                ks = set()
                for arg in n.args:
                    ks |= _resolve_key(arg, consts, loop_vars)
                    s_keys, p_keys = _extract_seq_keys(arg, consts, loop_vars)
                    ks |= s_keys | p_keys
                if ks:
                    record(writers if cname in _MAP_SET_HELPERS else removers, ks, n.lineno)

    def walk_block(stmts, map_vars, slot_vars, loop_vars):
        for st in stmts:
            if isinstance(st, ast.Assign):
                val = st.value
                ks = _extract_gmap_keys(val, consts, loop_vars)
                if ks:
                    is_slot = isinstance(val, ast.Call) and _call_id(val) == 'MapSlot'
                    dst_map = slot_vars if is_slot else map_vars
                    for t in st.targets:
                        if isinstance(t, ast.Name):
                            dst_map[t.id] = ks
                elif isinstance(val, (ast.Tuple, ast.List)):
                    for t in st.targets:
                        if isinstance(t, (ast.Tuple, ast.List)) and len(t.elts) == len(val.elts):
                            for te, ve in zip(t.elts, val.elts):
                                if isinstance(te, ast.Name):
                                    eks = _extract_gmap_keys(ve, consts, loop_vars)
                                    if eks:
                                        map_vars[te.id] = eks
                elif isinstance(val, (ast.GeneratorExp, ast.ListComp)) and len(val.generators) == 1:
                    gen = val.generators[0]
                    if isinstance(gen.target, ast.Name) and isinstance(gen.iter, (ast.Tuple, ast.List)):
                        elt_keys = [_resolve_key(e, consts, loop_vars) for e in gen.iter.elts]
                        if (
                            isinstance(val.elt, ast.Call)
                            and _call_id(val.elt) in ('_global_map', '_fac_map')
                            and len(val.elt.args) >= 4
                            and isinstance(val.elt.args[3], ast.Name)
                            and val.elt.args[3].id == gen.target.id
                        ):
                            for t in st.targets:
                                if isinstance(t, (ast.Tuple, ast.List)) and len(t.elts) == len(elt_keys):
                                    for te, eks in zip(t.elts, elt_keys):
                                        if isinstance(te, ast.Name) and eks:
                                            map_vars[te.id] = eks
                                elif isinstance(t, ast.Name):
                                    all_ks = set().union(*elt_keys) if elt_keys else set()
                                    if all_ks:
                                        map_vars[t.id] = all_ks
                scan_expr(st.value, map_vars, slot_vars, loop_vars)
            elif isinstance(st, ast.For):
                new_loop = dict(loop_vars)
                new_map = dict(map_vars)
                if isinstance(st.target, ast.Name):
                    # Case 1: `for key in ('fmt', 'fmx', ...):`
                    singles, _ = _extract_seq_keys(st.iter, consts, loop_vars)
                    if singles:
                        new_loop[st.target.id] = singles
                    # Case 2: `for m in fl_m:` where `fl_m` holds map registers
                    elif isinstance(st.iter, ast.Name) and st.iter.id in map_vars:
                        new_map[st.target.id] = map_vars[st.iter.id]
                    # Case 3: `for mp in (rly, rly0, rlyp, rlypt):`
                    elif isinstance(st.iter, (ast.Tuple, ast.List)):
                        combined = set()
                        for elt in st.iter.elts:
                            if isinstance(elt, ast.Name) and elt.id in map_vars:
                                combined |= map_vars[elt.id]
                        if combined:
                            new_map[st.target.id] = combined
                elif isinstance(st.target, (ast.Tuple, ast.List)) and st.target.elts:
                    # Case 4: `for key, val in (('fmx', px), ('fmy', py), ...):`
                    _, firsts = _extract_seq_keys(st.iter, consts, loop_vars)
                    if firsts and isinstance(st.target.elts[0], ast.Name):
                        new_loop[st.target.elts[0].id] = firsts
                walk_block(st.body, new_map, dict(slot_vars), new_loop)
                walk_block(st.orelse, dict(map_vars), dict(slot_vars), dict(loop_vars))
            elif isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                walk_block(st.body, {}, dict(mod_slots), {})
            elif isinstance(st, (ast.If, ast.While, ast.With, ast.AsyncWith, ast.Try)):
                test = getattr(st, 'test', None)
                if test is not None:
                    scan_expr(test, map_vars, slot_vars, loop_vars)
                for field in ('body', 'orelse', 'finalbody'):
                    body = getattr(st, field, None)
                    if body:
                        walk_block(body, dict(map_vars), dict(slot_vars), dict(loop_vars))
                for handler in getattr(st, 'handlers', []):
                    walk_block(handler.body, dict(map_vars), dict(slot_vars), dict(loop_vars))
            else:
                scan_expr(st, map_vars, slot_vars, loop_vars)

    walk_block(tree.body, {}, dict(mod_slots), {})
    return writers, removers


def check_rules(rules_dir=RULES):
    """Run all order & ownership-map contracts across `rules_dir`. Returns (stats_dict, violations)."""
    rules_dir = Path(rules_dir)
    files = sorted(rules_dir.rglob('*.py'))
    sources = [(path.relative_to(rules_dir).as_posix(), path.read_text(encoding='utf-8')) for path in files]

    # Sound pre-scan: discover any module-level constants aliasing a critical raw key, plus MapSlot definitions.
    discovered_const_names = set(_KNOWN_KEY_CONSTS)
    const_def_files = set()
    for rel, src in sources:
        if _RAW_KEY_FAST_RE.search(src):
            for m in _CONST_DEF_RE.finditer(src):
                if m.group(2) in CRITICAL_MAPS:
                    discovered_const_names.add(m.group(1))
                    const_def_files.add(rel)
        if 'MapSlot' in src:
            const_def_files.add(rel)

    raw_alt = '|'.join(re.escape(k) for k in sorted(CRITICAL_MAPS, key=len, reverse=True))
    const_alt = '|'.join(re.escape(c) for c in sorted(discovered_const_names, key=len, reverse=True))
    key_fast_re = re.compile(rf'[\'"](?:{raw_alt})[\'"]|\b(?:{const_alt})\b')

    # Parse ONLY files that can possibly define a critical constant/slot, emit/wrap orders, or mutate critical maps.
    parsed = {}
    need_orders = set()
    need_maps = set()
    for rel, src in sources:
        has_order = _may_emit_order(src)
        has_map = bool(_MAP_MUTATION_FAST_RE.search(src) and (key_fast_re.search(src) or 'MapSlot' in src))
        if has_order:
            need_orders.add(rel)
        if has_map:
            need_maps.add(rel)
        if has_order or has_map or rel in const_def_files:
            parsed[rel] = ast.parse(src, filename=rel)

    const_trees = [(rel, parsed[rel]) for rel in sorted(const_def_files) if rel in parsed]
    consts = _collect_str_consts(const_trees)
    mod_slots = _collect_mapslots(const_trees, consts)

    # If a MapSlot alias was discovered on a critical key, ensure any mutating file referencing that slot name is parsed.
    critical_slot_names = {nm for nm, ks in mod_slots.items() if ks & CRITICAL_MAPS.keys()}
    if critical_slot_names:
        slot_re = re.compile('|'.join(re.escape(nm) for nm in sorted(critical_slot_names, key=len, reverse=True)))
        for rel, src in sources:
            if rel not in need_maps and _MAP_MUTATION_FAST_RE.search(src) and slot_re.search(src):
                need_maps.add(rel)
                if rel not in parsed:
                    parsed[rel] = ast.parse(src, filename=rel)

    violations = []
    patrol_chokepoint_found = False
    addorder_files = set()
    all_writers = {}
    all_removers = {}

    for rel in sorted(need_orders):
        p_viols, add_calls, has_cp = _check_orders_in_file(rel, parsed[rel])
        if has_cp:
            patrol_chokepoint_found = True
        for f, line, detail in p_viols:
            violations.append(
                f'FAIL: {f}:{line}: Patrol order violation ({detail}) — '
                f'all mod Patrol orders MUST go through _patrol_to in tools/rules/{PATROL_OWNER}'
            )
        for f, line, detail in add_calls:
            addorder_files.add(f)
            if f not in ALLOWED_ADD_ORDER_MODULES:
                violations.append(
                    f'FAIL: {f}:{line}: raw AIOrders.addOrder call ({detail}) outside ALLOWED_ADD_ORDER_MODULES — '
                    'route through an existing order helper or declare ownership in tools/check_order_contracts.py'
                )

    for rel in sorted(need_maps):
        w, r = _scan_map_ops_in_file(rel, parsed[rel], consts, mod_slots)
        for k, sites in w.items():
            all_writers.setdefault(k, []).extend(sites)
        for k, sites in r.items():
            all_removers.setdefault(k, []).extend(sites)

    if not patrol_chokepoint_found:
        violations.append(
            f'FAIL: {PATROL_OWNER}: expected Patrol choke point `_patrol_to` (MakeEnum PATROL) not found'
        )

    for raw_key, contract in CRITICAL_MAPS.items():
        sites = sorted(all_writers.get(raw_key, ()))
        for f, line in sites:
            if f not in contract.writers:
                allowed = ', '.join(sorted(contract.writers))
                violations.append(
                    f'FAIL: {f}:{line}: undeclared writer to critical ownership map {contract.label!r} '
                    f'(declared owners: {allowed}) — route through the owning module or update '
                    'CRITICAL_MAPS in tools/check_order_contracts.py'
                )
        if contract.lifecycle == 'explicit-remove' and not all_removers.get(raw_key):
            violations.append(
                f'FAIL: critical non-TTL ownership map {contract.label!r} has no ObjectMap.remove/clear site '
                'anywhere in tools/rules/ (risk of permanent stale army/faction lock)'
            )

    stats = {
        'files': len(files),
        'addorder_modules': len(addorder_files),
        'critical_maps': len(CRITICAL_MAPS),
        'writer_sites': sum(len(v) for v in all_writers.values()),
        'remover_sites': sum(len(v) for v in all_removers.values()),
    }
    return stats, violations


def main(argv=None):
    rules_dir = Path(argv[0]) if argv else RULES
    stats, violations = check_rules(rules_dir)
    for msg in violations:
        print(msg)
    if violations:
        print(f'FAIL: {len(violations)} order/ownership contract violation(s) across {stats["files"]} rule modules')
        return 1
    print(
        f'PASS: {stats["files"]} rule modules satisfy order & ownership contracts '
        f'(Patrol -> {PATROL_OWNER}, {stats["addorder_modules"]} allowlisted addOrder modules, '
        f'{stats["critical_maps"]} critical maps: {stats["writer_sites"]} write / {stats["remover_sites"]} remove sites)'
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
