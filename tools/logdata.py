"""Validate telemetry at the reader boundary and give exports source/session identities.

Validation never discards raw evidence. Invalid records remain exportable with
errors, but cannot contribute to behavioral conclusions. IDs are match-local.
"""
from collections import Counter
from itertools import groupby
import math

import logschema


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def identity(value):
    return finite(value) and value > 0 and int(value) == value


def refused_order(row):
    """addOrder returned null. Older logs omit oid entirely, so keep those attempts."""
    return row.get('e') == 'order' and 'oid' in row and row['oid'] is None


def order_timeline(events):
    """Replay nested order callbacks in lifecycle order for stateful readers.

    Hooks log on return. A synchronous cancellation can print end, stop, order.
    Change only the slots of one identified order in one tick. Use the first
    stop and end when cleanup repeats those callbacks. Leave unrelated records,
    legacy rows and the source sequence intact.
    """
    rank = {'order': 0, 'phase': 1, 'stop': 2, 'end': 3}
    for (_, g), group in groupby(events, lambda e: (e.get('_session'), e.get('g'))):
        if not finite(g):
            yield from group
            continue
        tick = list(group)
        slots = {}
        for i, row in enumerate(tick):
            if row.get('e') in rank and identity(row.get('oid')):
                slots.setdefault((row.get('f'), row['oid']), []).append(i)
        for indices in slots.values():
            if len(indices) > 1:
                ordered = sorted((tick[i] for i in indices), key=lambda row: rank[row['e']])
                for i, row in zip(indices, ordered):
                    tick[i] = row
        seen = set()
        for row in tick:
            if row.get('e') in ('stop', 'end') and identity(row.get('oid')):
                key = row.get('f'), row['oid'], row['e']
                if key in seen:
                    continue
                seen.add(key)
            yield row


# These contracts cover the events used by the feedback analyzer. Other event
# kinds remain visible and are inventoried as unchecked, rather than called valid.
CONTRACTS = {
    'dact': {'a': dict, 'k': str},
    'micro': {'army': dict, 'to': str},
    'order': {'type': str},
    'end': {'type': str, 'why': (str, type(None))},
    'stop': {'type': str, 'why': (str, type(None))},
    'phase': {'to': 'number'},
    'rfail': {'r': str, 'at': 'number'},
    'trap': {'src': str},
    'bcamp': {'act': str, 'tgt': dict},
    'snap': {'armies': 'number', 'structs': 'number'},
    'aw': {'a': list, 'n': 'number'},
    'opcast': {'op': str},
    'opfail': {'op': str},
    'odead': {},
    'hunt': {'act': str},
    'call': {'fn': str},
}


def validate(event):
    if event.get('_parse') == 'failed':
        return []  # parser failures already have their own diagnostic
    errors = []
    if event.get('f') is not None and (not isinstance(event['f'], str) or not event['f'].strip()):
        errors.append('f must be a faction string')
    if not any(finite(event.get(field)) for field in ('g', 't')):
        errors.append('missing usable clock')
    for field in ('g', 't'):
        if event.get(field) is not None and not finite(event[field]):
            errors.append(f'{field} must be finite')
    for field, expected in CONTRACTS.get(event.get('e'), {}).items():
        value = event.get(field)
        good = finite(value) if expected == 'number' else isinstance(value, expected)
        if field not in event or not good or expected is str and not value.strip():
            errors.append(f'{field} missing or invalid')
    if event.get('e') in ('dact', 'micro', 'order', 'end', 'stop', 'snap', 'bcamp', 'aw', 'opcast', 'opfail', 'odead', 'hunt'):
        if not isinstance(event.get('f'), str):
            errors.append('f missing or invalid')
    if event.get('oid') is not None and not identity(event['oid']):
        errors.append('oid must be a positive integer')
    for key in ('at',) if event.get('e') == 'rfail' else ('to',) if event.get('e') == 'phase' else ():
        if finite(event.get(key)) and (event[key] < 0 or int(event[key]) != event[key]):
            errors.append(f'{key} must be a non-negative integer')
    if event.get('e') == 'opfail' and event.get('r') is not None and not finite(event['r']):
        errors.append('r must be a numeric reason code')
    if event.get('e') == 'call' and str(event.get('fn', '')).endswith('set_isAI'):
        if not isinstance(event.get('f'), str) or not any(isinstance(event.get(k), bool) for k in ('a1', 'r')):
            errors.append('AI-control event needs a faction and boolean state')
    if event.get('e') == 'bcamp' and event.get('hp') is not None:
        if not finite(event['hp']) or not 0 <= event['hp'] <= 100:
            errors.append('hp outside 0..100')
    for field in ('a', 'army', 'tgt', 's', 'near', 'pt', 'nt'):
        entity = event.get(field)
        if not isinstance(entity, dict):
            continue
        if entity.get('id') is not None and not identity(entity['id']):
            errors.append(f'{field}.id must be a positive integer')
        for name in ('k', 'o', 'p'):
            if entity.get(name) is not None and not isinstance(entity[name], str):
                errors.append(f'{field}.{name} must be text')
        for name in ('x', 'y'):
            if entity.get(name) is not None and not finite(entity[name]):
                errors.append(f'{field}.{name} must be finite')
    pending = [('', event)]
    while pending and len(errors) < 12:
        path, value = pending.pop()
        if isinstance(value, float) and not math.isfinite(value):
            errors.append(f'{path} contains a non-finite number')
        elif isinstance(value, dict):
            pending.extend((f'{path}.{k}'.lstrip('.'), v) for k, v in value.items() if not k.startswith('_'))
        elif isinstance(value, list):
            pending.extend((f'{path}[{i}]', v) for i, v in enumerate(value))
    return list(dict.fromkeys(errors))


def prepare(events, schema=None):
    """Copies with file-order session labels; clock resets never merge reused IDs. schema: the log contract of the
    build that wrote the log (logschema, docs/LOG-CONTRACT.md); every row is checked against it. Without one (logs
    archived before it), only the CONTRACTS kinds are checked."""
    result, session = [], 1
    previous = {}
    for event in events:
        reset = any(finite(event.get(key)) and key in previous and previous[key] - event[key] > 1
                    for key in ('t', 'g'))
        if reset:
            session += 1
            previous.clear()
        previous.update({key: event[key] for key in ('t', 'g') if finite(event.get(key))})
        errors = validate(event)
        if schema is not None and event.get('_parse') != 'failed':
            errors += logschema.check(event, schema)
        result.append(dict(event, _session=session, _validation_errors=errors,
                           _checked=schema is not None or event.get('e') in CONTRACTS))
    return result


def sessions(events):
    return sorted({e['_session'] for e in events})


def usable(event):
    """A fully parsed row with no validation error: the only rows a grader or report may draw conclusions from."""
    return event.get('_parse', 'full') == 'full' and not event['_validation_errors']


def load_prepared(path, kinds=None):
    """(prepared rows, schema) of one log file, the way `mod log` reads it: the same line numbering (`str.splitlines`
    of the UTF-8 text, so `_line` is the real 1-based log line) and the schema of the build that wrote an archived log
    (None when the archive is unverified or the log is not an archive).
    kinds: only rows of these `e` kinds are parsed (a 40 MB log parses in seconds); blank lines are preserved for
    filtered events so `_line` stays the real line, and filtering happens before session detection."""
    from pathlib import Path
    import aireport
    import logarchive
    path = Path(path)
    raw = path.read_bytes()
    lines = raw.decode('utf-8', errors='replace').splitlines()
    if kinds:
        want = tuple('AIMOD {e : %s,' % k for k in kinds)
        lines = [ln if any(w in ln for w in want) else '' for ln in lines]
    schema = logarchive.log_schema(path, logarchive.inspect_archive(path, raw))
    return prepare(aireport.parse_lines(lines), schema), schema


def load_events(path, kinds=None):
    """(usable events, dropped) of one log file, using `load_prepared` and keeping only `usable` rows.
    dropped: {'failed'|'salvaged'|'invalid': count} of the wanted rows that were left out, so a caller can say so."""
    prepared, _ = load_prepared(path, kinds)
    dropped = Counter()
    for e in prepared:
        if not usable(e):
            dropped['failed' if e.get('_parse') == 'failed' else 'salvaged' if e.get('_parse') == 'salvaged'
                    else 'invalid'] += 1
    return [e for e in prepared if usable(e)], dict(dropped)


_OBSERVER_ACTORS = {
    'edmg': ('v', 'src'), 'edead': ('v', 'kl', 'lasts'), 'bdead': ('b', 'kl'),
    'rsfull': ('a',), 'rsnoslot': ('s',),
}


def matches_faction(event, faction):
    """Keep the reporting faction authoritative. Observer rows without f can involve both sides."""
    if 'f' in event:
        return event['f'] == faction
    kind = event.get('e')
    if kind == 'sown':
        return faction in (event.get('o0'), event.get('o1'))
    if kind in ('weaten', 'bdead') and event.get('o') == faction:
        return True
    for key in _OBSERVER_ACTORS.get(kind, ()):
        actor = event.get(key)
        if isinstance(actor, dict) and actor.get('o') == faction:
            return True
    return False


def _positive_ids(parts):
    """Keep positive decimal IDs. Game IDs are i32, so skip oversized tokens from damaged rows."""
    numbers = (int(s) for s in parts if len(s) <= 10 and s.isdecimal())
    return [n for n in numbers if n > 0]


def arm_ids(text):
    """Order membership is logged as id/distance/besieger entries separated by pipes."""
    if not isinstance(text, str):
        return []
    return _positive_ids(part.partition('/')[0].strip() for part in text.split('|'))


def id_list(value):
    """Numeric arrays arrive as bracketed text from the game or lists from normalized readers."""
    if isinstance(value, str):
        value = value.strip()
        if value.startswith('[') and value.endswith(']'):
            value = value[1:-1]
        return _positive_ids(s.strip() for s in value.split(','))
    if isinstance(value, (list, tuple)):
        return [int(x) for x in value if identity(x)]
    return []


_ID_LISTS = {'open': ('a',), 'occ': ('occ', 'con'), 'mflux': ('a',), 'sact': ('sel', 'miss')}
_TARGET_IDS = {'afocus': 'tgt', 'gfx': 'tgt', 'gack': 'tgt', 'bdead': 'psid'}


def _references_entity(event, entity):
    # Match only known UID fields. nlarm.id counts idle units, bdead.uid is a building slot,
    # and other numeric targets and arrays include budgets, distances and status codes.
    kind = event.get('e')
    if kind in _TARGET_IDS:
        target = event.get(_TARGET_IDS[kind])
        if target == entity and identity(target):
            return True
    if kind in ('order', 'phase', 'stop', 'end', 'uleave') and entity in arm_ids(event.get('arm')):
        return True
    for key in _ID_LISTS.get(kind, ()):
        if entity in id_list(event.get(key)):
            return True
    if kind == 'open' and isinstance(event.get('tgts'), list):
        if any(isinstance(t, dict) and t.get('ps') == entity for t in event['tgts']):
            return True
    pending = [event]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            if value.get('id') == entity and not (value is event and kind == 'nlarm'):
                return True
            pending.extend(v for k, v in value.items() if not k.startswith('_'))
        elif isinstance(value, list):
            pending.extend(value)
    return False


def matches(event, faction=None, kinds=None, entity=None, order=None, session=None):
    if faction and not matches_faction(event, faction) or kinds and event.get('e') not in kinds:
        return False
    if session is not None and event['_session'] != session:
        return False
    if order is not None and event.get('oid') != order:
        return False
    return entity is None or (identity(entity) and _references_entity(event, entity))


def audit(events):
    invalid = [e for e in events if e['_validation_errors']]
    checked = sum(e.get('_checked', e.get('e') in CONTRACTS) for e in events)
    return {'checked_events': checked, 'invalid_events': len(invalid),
            'usable_events': sum(not e['_validation_errors'] and e.get('_parse', 'full') == 'full' for e in events),
            'unchecked_event_kinds': dict(Counter(e.get('e') for e in events
                                                  if not e.get('_checked', e.get('e') in CONTRACTS))),
            'sessions': [{'id': sid, 'events': sum(e['_session'] == sid for e in events)} for sid in sessions(events)]}


def _json_value(value, field=None):
    if isinstance(value, dict):
        return {k: _json_value(v, k) for k, v in value.items() if not k.startswith('_')}
    if isinstance(value, list):
        return [_json_value(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None  # invalid data is explicit in validation_errors and the source line remains addressable
    if field in ('id', 'oid') and identity(value):
        return int(value)
    return value


def export_record(event, source_sha256):
    line = event.get('_line')
    record = {'schema_version': 1, 'source_sha256': source_sha256,
              'record_id': f'{source_sha256}:{line}', 'session': event['_session'], 'line': line,
              'parse_status': event.get('_parse', 'full'), 'validation_errors': event['_validation_errors'],
              'event': _json_value(event)}
    if event.get('_raw'):
        record['raw_excerpt'] = event['_raw']
    return record
