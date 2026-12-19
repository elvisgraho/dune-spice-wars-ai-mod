"""Single input-boundary integer normalization for AIMOD log rows (LLM-STEERING.md §1).

`aireport.parse_lines` parses every numeric atom as Python `float` (`7.0`, `42.0`, `5.0`, `12.0`).
Every sidecar ingestion path (live tailing, replay, startup catch-up, and direct row feeds) passes
rows through `normalize_row`:
- Schema-declared integer fields (`gcap.rq`, `gcap.cmd`, `greq.rid`, `gack.rev`, `cnest.n`, `cnasm.n`,
  `cnv.n`, `cnr.n`, `cnf.n`, `gcmd.did`, `gcmd.rev`, `gcmd.pol`, etc.) become exact Python `int`.
- Booleans (`True`/`False`), fractional floats (`7.5`), nonfinite floats (`NaN`/`inf`), non-numbers,
  and out-of-range values are rejected (raising ValueError when `strict=True`, or stripped and recorded
  in `errors` when `strict=False`).
- Fractional game and wall clocks (`g`, `t`, `ot`) are preserved as finite numbers (booleans and
  nonfinite values are rejected)."""
import math

INT_MAX = 0x7FFFFFFF

# Row kind -> {field: (min_inclusive, max_inclusive)}
INT_FIELDS = {
    'gcap': {'rq': (0, INT_MAX), 'cmd': (0, INT_MAX), 'v': (1, 1000)},
    'gack': {'rev': (0, INT_MAX), 'tgt': (0, INT_MAX), 'did': (1, INT_MAX), 'pol': (0, INT_MAX)},
    'gfx': {'rev': (0, INT_MAX), 'tgt': (0, INT_MAX)},
    'greq': {'rid': (1, INT_MAX), 'rev': (0, INT_MAX), 'link': (0, INT_MAX), 'late': (0, 1)},
    'gcmd': {'did': (1, INT_MAX), 'rev': (0, INT_MAX), 'pol': (0, INT_MAX), 'exp_rev': (0, INT_MAX),
             'council': (1, INT_MAX), 'votes': (0, INT_MAX), 'late': (0, 1)},
    'cnest': {'n': (0, INT_MAX), 'el': (0, 1), 'hold': (0, 1), 'us': (0, INT_MAX)},
    'cnasm': {'n': (0, INT_MAX), 'my': (0, INT_MAX)},
    'cnv': {'n': (0, INT_MAX), 'v': (0, INT_MAX), 'fr': (0, INT_MAX), 'w': (0, 1)},
    'cnr': {'n': (0, INT_MAX)},
    'cnf': {'n': (0, INT_MAX)},
    'order': {'oid': (0, INT_MAX), 'n': (0, INT_MAX)},
    'phase': {'oid': (0, INT_MAX), 'ph': (0, 100), 'to': (0, 100)},
    'end': {'oid': (0, INT_MAX)},
    'stop': {'oid': (0, INT_MAX)},
    'dmode': {'m': (0, 100)},
    'rpon': {'rule': (-1, INT_MAX)},
    'tquote': {'gq': (0, INT_MAX), 'gq2': (0, INT_MAX), 'aq': (0, INT_MAX), 'vd': (0, INT_MAX)},
    'bkill': {'lvl': (0, 100)},
}

# Fractional game/wall clocks preserved as finite numbers (never truncated to int).
CLOCK_FIELDS = ('g', 't', 'ot')
ENTITY_FIELDS = ('tgt', 'mission', 's')


def normalize_int(value, lo=0, hi=INT_MAX, label='field'):
    """Convert an integral int/float to Python `int` within [lo, hi].
    Rejects booleans, fractional floats, nonfinite floats, non-numbers, and out-of-range values."""
    if isinstance(value, bool):
        raise ValueError(f'{label}: boolean {value!r} is not an integer')
    if isinstance(value, int):
        iv = value
    elif isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f'{label}: nonfinite value {value!r} is not an integer')
        if not value.is_integer():
            raise ValueError(f'{label}: fractional value {value!r} is not an integer')
        iv = int(value)
    else:
        raise ValueError(f'{label}: expected integer, got {value!r}')
    if iv < lo or iv > hi:
        raise ValueError(f'{label}: value {iv} outside [{lo}, {hi}]')
    return iv


def _check_clock(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f'{label}: expected finite clock number, got {value!r}')
    return value


def normalize_row(row, *, strict=False, errors=None):
    """Return a normalized copy of parsed AIMOD `row` without mutating the input dict.
    - Schema-declared integer fields become Python `int`.
    - Fractional clocks (`g`, `t`, `ot`) are validated finite and preserved.
    - Nested entity `id` fields on `tgt`/`mission`/`s` dicts become Python `int`.
    - Invalid fields raise ValueError when `strict=True`, else are stripped and recorded in `errors`."""
    if not isinstance(row, dict):
        if strict:
            raise ValueError(f'row must be a dict, got {row!r}')
        if errors is not None:
            errors.append(f'row: expected dict, got {type(row).__name__}')
        return {}
    out = dict(row)
    kind = out.get('e')

    for clk in CLOCK_FIELDS:
        if clk in out and out[clk] is not None:
            try:
                out[clk] = _check_clock(out[clk], f'{kind}.{clk}')
            except ValueError as err:
                if strict:
                    raise
                if errors is not None:
                    errors.append(str(err))
                out.pop(clk, None)

    spec = INT_FIELDS.get(kind)
    if spec:
        for field, (lo, hi) in spec.items():
            if field in out and out[field] is not None:
                try:
                    out[field] = normalize_int(out[field], lo, hi, f'{kind}.{field}')
                except ValueError as err:
                    if strict:
                        raise
                    if errors is not None:
                        errors.append(str(err))
                    out.pop(field, None)

    for ekey in ENTITY_FIELDS:
        ent = out.get(ekey)
        if isinstance(ent, dict) and 'id' in ent and ent['id'] is not None:
            try:
                eid = normalize_int(ent['id'], 0, INT_MAX, f'{kind}.{ekey}.id')
                out[ekey] = {**ent, 'id': eid}
            except ValueError as err:
                if strict:
                    raise
                if errors is not None:
                    errors.append(str(err))
                copy = dict(ent)
                copy.pop('id', None)
                out[ekey] = copy

    return out


def parse_normalized_lines(lines, *, strict=False, errors=None):
    """Parse raw log lines through `aireport.parse_lines` and normalize every row at the input boundary."""
    from aireport import parse_lines
    return [normalize_row(r, strict=strict, errors=errors) for r in parse_lines(lines)]
