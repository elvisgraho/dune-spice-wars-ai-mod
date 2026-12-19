"""The AIMOD log contract (docs/LOG-CONTRACT.md): every row kind a build can write, declared while it is emitted, and
the check of a logged row against it."""
import re
import sys
from pathlib import Path

WRITER = frozenset({'e', 't', 'g'})  # e: the kind; build_log stamps t (app s) and g (game s) on every row
TAGS = frozenset({'str', 'int', 'num', 'bool', 'ent', 'list', 'any'})
KEY_TAGS = {'f': 'str', 'tf': 'str', 'aid': 'int', 'cid': 'int', 'did': 'int'}  # a field of this key is always this tag (f: the faction's kind, read through a dyn register; tf: the kind of the owner of a campaign's base, or '-'; aid: order-linked forecast attempt id; cid: campaign generation id; did: v4 command decision id)
_KIND = re.compile(r'[a-z][A-Za-z0-9_]*')
SCHEMA = {}  # kind -> [{'fields': {field: tag}, 'exact': bool, 'src': the first site that logs it}]
DECLARED = []  # one entry per emitted log call of this build (test_log_schema: as many as Call ops to the log helper)


def clear():
    SCHEMA.clear()
    DECLARED.clear()


def tag(cx, t, f64):
    """The tag of a logged register of type t. f64: how its writer logs an f64 ('int' after a ToInt, else 'num')."""
    kind = cx.code.types[t].kind.value  # HL type kinds: 1-4 ui8 / ui16 / i32 / i64, 5-6 f32 / f64, 7 bool
    if kind in (5, 6):
        return f64
    if kind in (1, 2, 3, 4):
        return 'int'
    if kind == 7:
        return 'bool'
    if kind == 18:  # an enum prints as its constructor, a word: `Atreides`, `Attack(ent.Army)`
        return 'str'
    if t in (cx.t('ent.Entity'), cx.t('ent.Army'), cx.t('ent.Structure')):
        return 'ent'
    return 'str' if t == cx.t('String') else 'any'


def reg_tag(fb, reg, f64):
    """The tag of logged register reg of fb. A Dyn from FB.get takes the static type its path declares when that is
    a number, a bool, an enum or a String: the field's raw value is boxed, so an f64 logs as a number ('num'). An
    entity read that way stays 'any' (only an entity-typed register goes through the entity describer)."""
    t = tag(fb.cx, fb.regs[reg], f64)
    st = fb.dyn_static.get(reg) if t == 'any' else None
    if st is not None and tag(fb.cx, st, 'num') in ('int', 'num', 'bool', 'str'):
        return tag(fb.cx, st, 'num')
    return t


def caller():
    """'module.py:line' of the code that asked for the row (frames in the log helpers themselves are skipped)."""
    f = sys._getframe(1)
    while f is not None and Path(f.f_code.co_filename).name in ('logschema.py', 'common.py', 'inject.py', 'support.py'):
        f = f.f_back
    return f'{Path(f.f_code.co_filename).name}:{f.f_lineno}' if f is not None else '?'


def declare(kind, fields, exact, src):
    """One site logs `kind` with `fields` [(key, tag)]. exact: the row always has every field (a rule row: all set
    before the log call); else a hook row, which may lack a field whose value threw."""
    fields = [(k, KEY_TAGS.get(k, t) if t == 'any' else t) for k, t in fields]
    keys = [k for k, _ in fields]
    if not isinstance(kind, str) or not _KIND.fullmatch(kind):
        raise ValueError(f'{src}: log kind {kind!r} is not an identifier')
    if WRITER.intersection(keys) or len(set(keys)) != len(keys):
        raise ValueError(f'{src}: {kind} fields {keys} repeat a key or use one the writer owns {sorted(WRITER)}')
    if not all(t in TAGS for _, t in fields):
        raise ValueError(f'{src}: {kind} field tags {[t for _, t in fields]} outside {sorted(TAGS)}')
    DECLARED.append(src)
    variants = SCHEMA.setdefault(kind, [])
    if not any(v['fields'] == dict(fields) and v['exact'] == exact for v in variants):
        variants.append({'fields': dict(fields), 'exact': exact, 'src': src})


def snapshot():
    return {k: [dict(v, fields=dict(v['fields'])) for v in vs] for k, vs in sorted(SCHEMA.items())}


def _fits(value, tag):
    if value is None or tag == 'any':
        return True
    if tag == 'str':  # strings are logged unquoted: "12" or "true" parse back as a number or a bool
        return not isinstance(value, (dict, list))
    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if tag == 'int':  # aireport reads every number as a float
        return number and float(value).is_integer()
    if tag == 'num':
        return number
    if tag == 'bool':
        return isinstance(value, bool)
    if tag == 'ent':
        return isinstance(value, dict)
    return isinstance(value, (list, str))  # list: a hand-built "[...]" text parses as a list, or stays text when cut


def check(event, schema):
    """Errors of one parsed row against the schema of the build that wrote it ([] when it fits a variant)."""
    kind = event.get('e')
    variants = schema.get(kind) if isinstance(kind, str) else None
    if not variants:
        return [f'kind {kind!r} is not logged by this build']
    keys = {k for k in event if not k.startswith('_')} - WRITER
    for v in variants:
        if (keys == v['fields'].keys() if v['exact'] else keys <= v['fields'].keys()) \
                and all(_fits(event[k], v['fields'][k]) for k in keys):
            return []
    sites = ', '.join(v['src'] for v in variants[:3])
    return [f'{kind}: fields {sorted(keys)} fit none of its {len(variants)} declared variants ({sites})']
