"""Experiment history store (docs/STRATEGY-FEEDBACK.md 6): one hypothesis per owner, kept across revisions, with what was
observed, what is proposed and what was tested kept in separate fields.

An append-only JSONL file (`validation/experiments.jsonl`, committed: the history is project history). Three event types:

- `hypothesis`: id, owner (the rule file that owns the decision), title, `facts` (observed, each with a cite: session hash,
  lines), `explanation` (proposed, never a fact), `alternative`, `against` (the strongest reason the original choice may be
  right), `prediction` (falsifiable), `watch` (the cost to watch), `revision` it was proposed at, optional `supersedes`.
- `result`: id, revision, runs (cited reviews: archive hash prefix + session), `effect` (tested), `regressions`, `verdict`
  (keep / revert / inconclusive).
- `note`: free text on an id.

The state of an id is derived by replaying the file; nothing is edited in place. `add` refuses a second hypothesis on an owner
whose earlier one has no verdict, unless it names that one in `supersedes` (an unresolved patch is not repeated under a new
description). A verdict needs at least one cited run. This module decides nothing about play: it stores what a person or the
patching agent recorded.

    python tools/strategyexp.py add ID --owner rules/x.py --title T --fact "text|session|lines" ... --explanation E --prediction P
    python tools/strategyexp.py result ID --revision R --run HASH:S ... --effect E --verdict keep|revert|inconclusive
    python tools/strategyexp.py list [--open] | show ID | note ID TEXT
"""
import argparse
import json
from pathlib import Path

DEFAULT = Path(__file__).resolve().parents[1] / 'validation' / 'experiments.jsonl'
VERDICTS = ('keep', 'revert', 'inconclusive')
HYPOTHESIS_FIELDS = ('title', 'owner', 'facts', 'explanation', 'alternative', 'against', 'prediction', 'watch', 'revision', 'supersedes')


class ExperimentError(ValueError):
    pass


def load(path=DEFAULT):
    """The events in file order. A malformed line is an error: the history is never silently truncated."""
    p = Path(path)
    if not p.exists():
        return []
    out = []
    for n, line in enumerate(p.read_text(encoding='utf-8').splitlines(), 1):
        if not line.strip():
            continue
        try:
            ev = json.loads(line)
        except ValueError as exc:
            raise ExperimentError(f'{p}:{n}: not JSON ({exc})') from None
        if ev.get('type') not in ('hypothesis', 'result', 'note') or not ev.get('id'):
            raise ExperimentError(f'{p}:{n}: needs a type (hypothesis / result / note) and an id')
        out.append(ev)
    return out


def state(events):
    """{id: {...hypothesis fields, 'results': [...], 'notes': [...], 'verdict': last verdict or None, 'status'}}."""
    out = {}
    for ev in events:
        if ev['type'] == 'hypothesis':
            if ev['id'] in out:
                raise ExperimentError(f'hypothesis {ev["id"]} appears twice')
            out[ev['id']] = dict({k: ev.get(k) for k in HYPOTHESIS_FIELDS}, id=ev['id'], results=[], notes=[], verdict=None)
        elif ev['id'] not in out:
            raise ExperimentError(f'{ev["type"]} for unknown hypothesis {ev["id"]}')
        elif ev['type'] == 'result':
            out[ev['id']]['results'].append({k: ev.get(k) for k in ('revision', 'runs', 'effect', 'regressions', 'verdict')})
            out[ev['id']]['verdict'] = ev['verdict']
        else:
            out[ev['id']]['notes'].append(ev.get('text'))
    for h in out.values():
        h['status'] = 'open' if h['verdict'] is None else h['verdict']
    for h in out.values():   # a superseded hypothesis is closed by its successor
        if h['supersedes'] in out and out[h['supersedes']]['verdict'] is None:
            out[h['supersedes']]['status'] = f'superseded by {h["id"]}'
    return out


def _append(path, ev):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open('a', encoding='utf-8', newline='\n') as fh:
        fh.write(json.dumps(ev, ensure_ascii=False, sort_keys=True) + '\n')


def _fact(text):
    """'what was observed|session hash prefix|lines' -> a cited fact; the cite is required: an uncited fact is a guess."""
    parts = [x.strip() for x in text.split('|')]
    if len(parts) != 3 or not all(parts):
        raise ExperimentError(f'fact {text!r} must be "text|session|lines" (every fact cites its rows)')
    return {'text': parts[0], 'session': parts[1], 'lines': parts[2]}


def add(path, id, owner, title, facts, explanation, prediction, alternative=None, against=None, watch=None, revision=None, supersedes=None):
    ev = state(load(path))
    if id in ev:
        raise ExperimentError(f'{id} exists')
    if not facts:
        raise ExperimentError('a hypothesis needs at least one cited fact')
    if not prediction:
        raise ExperimentError('a hypothesis needs a falsifiable prediction')
    open_same = [h['id'] for h in ev.values() if h['owner'] == owner and h['status'] == 'open']
    if open_same and supersedes not in open_same:
        raise ExperimentError(f'owner {owner} has the unresolved {", ".join(open_same)}: record its result or name it in --supersedes')
    if supersedes and supersedes not in ev:
        raise ExperimentError(f'--supersedes {supersedes}: unknown')
    row = {'type': 'hypothesis', 'id': id, 'owner': owner, 'title': title, 'facts': [_fact(f) for f in facts], 'explanation': explanation,
           'alternative': alternative, 'against': against, 'prediction': prediction, 'watch': watch, 'revision': revision, 'supersedes': supersedes}
    _append(path, row)
    return row


def result(path, id, revision, runs, effect, verdict, regressions=None):
    if verdict not in VERDICTS:
        raise ExperimentError(f'verdict must be one of {VERDICTS}')
    if id not in state(load(path)):
        raise ExperimentError(f'unknown {id}')
    if not runs:
        raise ExperimentError('a result cites at least one run (hash:session)')
    row = {'type': 'result', 'id': id, 'revision': revision, 'runs': list(runs), 'effect': effect, 'regressions': regressions, 'verdict': verdict}
    _append(path, row)
    return row


def note(path, id, text):
    if id not in state(load(path)):
        raise ExperimentError(f'unknown {id}')
    _append(path, {'type': 'note', 'id': id, 'text': text})


def format_state(st, only_open=False):
    lines = []
    for h in st.values():
        if only_open and h['status'] != 'open':
            continue
        lines.append(f'{h["id"]} [{h["status"]}] {h["owner"]}: {h["title"]} (rev {h["revision"]}; {len(h["facts"])} cited facts, {len(h["results"])} results)')
    return lines


def format_one(h):
    out = [f'{h["id"]} [{h["status"]}] {h["title"]}', f'  owner {h["owner"]}  revision {h["revision"]}'
           + (f'  supersedes {h["supersedes"]}' if h['supersedes'] else '')]
    out += [f'  FACT {f["text"]} (session {f["session"]}, lines {f["lines"]})' for f in h['facts']]
    for key, label in (('explanation', 'PROPOSED'), ('alternative', 'ALTERNATIVE'), ('against', 'AGAINST'), ('prediction', 'PREDICTION'), ('watch', 'WATCH')):
        if h[key]:
            out.append(f'  {label} {h[key]}')
    for r in h['results']:
        out.append(f'  TESTED rev {r["revision"]} runs {", ".join(r["runs"])}: {r["effect"]} | regressions {r["regressions"] or "none recorded"} | {r["verdict"]}')
    out += [f'  NOTE {n}' for n in h['notes']]
    return '\n'.join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--file', default=str(DEFAULT))
    sub = ap.add_subparsers(dest='cmd', required=True)
    a = sub.add_parser('add')
    a.add_argument('id')
    a.add_argument('--owner', required=True)
    a.add_argument('--title', required=True)
    a.add_argument('--fact', action='append', default=[], help='"text|session|lines", repeatable')
    a.add_argument('--explanation', required=True)
    a.add_argument('--prediction', required=True)
    a.add_argument('--alternative')
    a.add_argument('--against')
    a.add_argument('--watch')
    a.add_argument('--revision')
    a.add_argument('--supersedes')
    r = sub.add_parser('result')
    r.add_argument('id')
    r.add_argument('--revision', required=True)
    r.add_argument('--run', action='append', default=[], help='archive hash prefix:session, repeatable')
    r.add_argument('--effect', required=True)
    r.add_argument('--verdict', required=True, choices=VERDICTS)
    r.add_argument('--regressions')
    n = sub.add_parser('note')
    n.add_argument('id')
    n.add_argument('text')
    ls = sub.add_parser('list')
    ls.add_argument('--open', action='store_true')
    sh = sub.add_parser('show')
    sh.add_argument('id')
    args = ap.parse_args(argv)
    try:
        if args.cmd == 'add':
            add(args.file, args.id, args.owner, args.title, args.fact, args.explanation, args.prediction, args.alternative, args.against,
                args.watch, args.revision, args.supersedes)
        elif args.cmd == 'result':
            result(args.file, args.id, args.revision, args.run, args.effect, args.verdict, args.regressions)
        elif args.cmd == 'note':
            note(args.file, args.id, args.text)
        elif args.cmd == 'list':
            print('\n'.join(format_state(state(load(args.file)), args.open)))
        else:
            st = state(load(args.file))
            if args.id not in st:
                raise ExperimentError(f'unknown {args.id}')
            print(format_one(st[args.id]))
    except ExperimentError as exc:
        print(f'strategyexp: {exc}')
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
