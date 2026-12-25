"""What one archived match can answer: its outcome category, the row that cuts its review, and what damaged it.

    matchoutcome.py LOG... [--json] [--tally]    one line per session of each archive (identical archives counted once)

`classify(rows)` takes the prepared rows of ONE session (logdata.prepare output, `_session` all equal) and returns the
category, read from the `win` row of rules/winend.py directly (not from winrow.py's stop message, which prints the same line
for both flags, and not from benchmetrics' survivor inference, which stays a diagnostic):

- `win`: a usable `win` row with `blk` 0 and a known faction as winner. The game really ended. `reward` is 1 for the winner
  and 0 for each other participant; whether the run settings qualify for a comparison is `cohort` / `issues` (a verified
  win says nothing about win rates by itself).
- `milestone`: `blk` 1, the engine's own condition was reached under a blocked rule and the game went on. No reward (null for
  everybody). `cut_line` is that row: a review stops there, because the emitter records only the FIRST crossing, so
  later silence proves nothing. `exercise_censored` says when a blocked condition cut a single-route exercise.
- `censored`: no verified winner. `reason`: `timeout` (the runner's time cap), `missing_hook` (the build that wrote the log
  has no `win` row), `truncated` (a later session restarted the game, or the runner saw a crash / frozen clock / win that
  the log lacks), `unknown_winner` (a `win` row that cannot be read or names no faction, or two disagree) or `unknown_stop`
  (no `win` row and nothing recorded about how the match ended: every archive from before launch capture). `reward` is
  None for everybody. Never award a win for leading on villages, ETA or survival at cutoff.

Engine-enabled routes (`engine_routes`: what the scenario left unblocked) are kept apart from the planner-considered
routes (`planner_routes`: `vplan.en`, rules/bkill.py `_routes_enabled`, which reads "none enabled" as "all three considered"),
so `vplan.en=7` in a blocked exercise is not a statement about the engine.

`session_record` adds the damage found in the same rows: traps, rule failures, snapshot gaps, AI-off periods and unusable
rows (`flags`; `clean` = none), counted for the whole session (`findings`, still useful after a cut) and before the cut
(what the review reads). `tally` counts sessions per revision, so a build that crashes cannot improve its record by dropping
games. Every event is referenced as `ref(...)`: archive SHA-256, session, line, game time.
Offline tests may check this module's mechanics with fixture rows; nothing here is a win rate or a preferred strategy."""
import argparse
import collections
import json
import re
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import logdata  # noqa: E402

VERSION = 1          # bump when a category, cut row or flag changes: cached reviews that embed them are keyed by it
FACTIONS = ('Atreides', 'Harkonnen', 'Smugglers', 'Fremen', 'Corrino', 'Ecaz', 'Vernius')
BLOCKABLE = ('Hegemony', 'Political', 'Economy')
ROUTE_BITS = (('Hegemony', 1), ('Economy', 2), ('Political', 4))  # rules/bkill.py `_routes_enabled`: heg, choam, gov
LOAD_KINDS = ('win', 'trap', 'rfail', 'snap', 'vplan')  # rows read per archive; plus the set_isAI call rows
GAP_S = 300          # game s: snapshots of the match this far apart are a coverage gap (`snap` comes every ~30 s per faction)
AI_OFF_SETUP_S = 60  # game s: a faction's AI may be off this long at the start (the constructor's row precedes `ai true`)
_WIN_TEXT = re.compile(r'\be : win,')


# ---- references --------------------------------------------------------------------------------------------------------

def ref(sha256, session, line, g=None):
    """The citation of one event: `<sha256[:16]>:s<session>:L<line>` plus `:g<game seconds>`."""
    return f'{sha256[:16]}:s{session}:L{line}' + (f':g{g:.0f}' if isinstance(g, (int, float)) else '')


def _g(e):
    g = e.get('g')
    return float(g) if logdata.finite(g) else None


# ---- classification ----------------------------------------------------------------------------------------------------

def _win_rows(rows):
    """(usable `win` rows, damaged rows that look like one): a row whose parse failed or fails validation is damaged."""
    good, bad = [], []
    for e in rows:
        if e.get('e') == 'win':
            (good if logdata.usable(e) else bad).append(e)
        elif e.get('_parse') == 'failed' and _WIN_TEXT.search(e.get('_raw') or ''):
            bad.append(e)
    return good, bad


def participants(rows):
    """The factions the session's rows show playing: those with `snap` or AI-control rows, in the order of FACTIONS."""
    seen = {e['f'] for e in rows if e.get('f') in FACTIONS and (e.get('e') == 'snap' or e.get('e') == 'call')}
    return [f for f in FACTIONS if f in seen]


def classify(rows, schema=None, stop=None, last_session=True, scenario_routes=None):
    """The outcome of one session (see the module doc). rows: prepared rows of ONE session in file order. schema: the log
    contract of the build that wrote the log (None: unknown, so a missing `win` row cannot be called a missing hook). stop:
    how the runner ended the match (`win`, `time`, `frozen`, `crash`, ...) or None when unrecorded; it describes the LAST
    session only. last_session: False when another session follows in the file (the game was restarted).
    scenario_routes: the dict of `engine_routes` for the run, for `exercise_censored`.
    Returns {'category', 'reason', 'winner', 'victory', 'blk', 'g', 't', 'line', 'cut_line', 'cut_g', 'n_win_rows', 'reward',
    'participants', 'exercise_censored', 'detail'}."""
    sessions = {e['_session'] for e in rows if '_session' in e}
    if len(sessions) > 1:
        raise ValueError(f'classify takes the rows of one session, got sessions {sorted(sessions)}')
    good, bad = _win_rows(rows)
    people = participants(rows)
    out = {'category': 'censored', 'reason': None, 'winner': None, 'victory': None, 'blk': None, 'g': None, 't': None,
           'line': None, 'cut_line': None, 'cut_g': None, 'n_win_rows': len(good), 'reward': None, 'participants': people,
           'exercise_censored': None, 'detail': ''}
    first = min(good + bad, key=lambda e: e['_line']) if good or bad else None
    if first is not None:  # the review ends at the first win-looking row, damaged or not: whatever follows is another game
        out.update(line=first['_line'], cut_line=first['_line'], cut_g=_g(first), g=_g(first))
    if bad and (not good or min(e['_line'] for e in bad) < min(e['_line'] for e in good)):
        out.update(reason='unknown_winner', detail='a win row exists but is unreadable or invalid')
        return out
    if good:
        row = good[0]
        same = all((r.get('v'), r.get('f'), r.get('blk')) == (row.get('v'), row.get('f'), row.get('blk')) for r in good)
        victory, winner, blk = row.get('v'), row.get('f'), row.get('blk')
        out.update(victory=victory if isinstance(victory, str) else None, blk=blk if blk in (0, 1) else None, t=row.get('t'))
        if not same:
            out.update(reason='unknown_winner', detail='several win rows disagree')
        elif blk not in (0, 1) or isinstance(blk, bool) or not isinstance(victory, str) or not victory:
            out.update(reason='unknown_winner', detail='win row has no valid victory or blk')
        elif blk == 1:
            out.update(category='milestone', winner=winner if winner in FACTIONS else None, detail='engine condition reached under a blocked rule')
            if scenario_routes and scenario_routes.get('known') and scenario_routes['enabled'] != ['Supremacy']:
                out['exercise_censored'] = victory not in scenario_routes['enabled']
        elif winner not in FACTIONS:
            out.update(reason='unknown_winner', detail=f'winner {winner!r} is not one of {FACTIONS}')
        else:
            everyone = list(dict.fromkeys(people + [winner]))
            out.update(category='win', winner=winner, reward={f: int(f == winner) for f in everyone})
        return out
    if schema is not None and 'win' not in schema:
        out.update(reason='missing_hook', detail='the build that wrote the log has no win row')
    elif not last_session:
        out.update(reason='truncated', detail='a later session in the file restarted the game')
    elif stop == 'time':
        out.update(reason='timeout', detail='the runner stopped the match at its time cap')
    elif stop in ('win', 'frozen', 'crash', 'unreached', 'error'):
        out.update(reason='truncated', detail=f'the runner recorded stop `{stop}` but the log holds no win row')
    else:
        out.update(reason='unknown_stop', detail='no win row and no recorded stop reason')
    return out


def category(rows, **kw):
    """The category of `classify`: 'win', 'milestone' or 'censored'."""
    return classify(rows, **kw)['category']


def cut_rows(rows, outcome):
    """The rows a review may read: the session's rows up to and including the cutting row, in file order. Rows after it
    (the same tick's later rows included) never reach the review. Without a cut row every row stays."""
    cut = outcome.get('cut_line')
    return list(rows) if cut is None else [e for e in rows if e['_line'] <= cut]


def split_sessions(rows):
    """{session: rows} in file order."""
    out = {}
    for e in rows:
        out.setdefault(e['_session'], []).append(e)
    return out


# ---- routes ------------------------------------------------------------------------------------------------------------

def engine_routes(launch=None):
    """The victories the ENGINE leaves open for a run, from its launch record's scenario: {'known', 'enabled', 'blocked',
    'basis'}. Known only when the scenario blocks victories through `allFactionsNewGame` (its blocked array minus
    `allowVictories`; Supremacy is never blocked). Anything else is unknown: the archived boot patches alone cannot say
    whether a blocked array was built, and `vplan.en` is the planner's view (`planner_routes`), not the engine's."""
    setup = (launch or {}).get('setup') or {}
    if setup.get('blocking') and isinstance(setup.get('enabled_victories'), list):
        return {'known': True, 'enabled': list(setup['enabled_victories']), 'blocked': list(setup['blocked_victories'] or []),
                'basis': 'scenario allowVictories over the allFactionsNewGame blocked array'}
    return {'known': False, 'enabled': None, 'blocked': None, 'basis': 'no launch record of the scenario'}


def planner_routes(rows):
    """The routes the planner considered: {'masks': {en: row count}, 'considered': names in the last mask}. `vplan.en` is
    rules/bkill.py `_routes_enabled`: bit 1 Hegemony, 2 Economy (CHOAM), 4 Political (Governor); all three set when the
    engine blocks all three."""
    seen = [int(e['en']) for e in rows if e.get('e') == 'vplan' and logdata.usable(e) and logdata.finite(e.get('en'))
            and int(e['en']) == e['en']]  # the log writes numbers as floats
    masks = collections.Counter(seen)
    last = seen[-1] if seen else None
    considered = [n for n, bit in ROUTE_BITS if last is not None and last & bit]
    return {'masks': dict(masks), 'considered': considered}


# ---- damage ------------------------------------------------------------------------------------------------------------

def ai_off_periods(rows):
    """[(faction, from_g, to_g or None)] where a `set_isAI` call row switched an AI off; None: still off at the session's last
    row. Periods longer than AI_OFF_SETUP_S (or open) make the controls ambiguous (`ambiguous_controls`)."""
    state, since, out = {}, {}, []
    for e in rows:
        fn = e.get('fn')
        if e.get('e') != 'call' or not isinstance(fn, str) or not fn.endswith('set_isAI') or not logdata.usable(e):
            continue
        on = e.get('a1') if isinstance(e.get('a1'), bool) else e.get('r')
        f, g = e.get('f'), _g(e)
        if not isinstance(on, bool) or g is None or f not in FACTIONS:
            continue
        if not on and state.get(f, True):
            since[f] = g
        elif on and not state.get(f, True):
            out.append((f, since.pop(f), g))
        state[f] = on
    out.extend((f, g, None) for f, g in since.items())
    return sorted(out, key=lambda p: (p[1], p[0]))


def snapshot_gaps(rows):
    """[(from_g, to_g)] where consecutive `snap` rows of the session are more than GAP_S game seconds apart."""
    gs = sorted(g for e in rows if e.get('e') == 'snap' and logdata.usable(e) and (g := _g(e)) is not None)
    return [(a, b) for a, b in zip(gs, gs[1:]) if b - a > GAP_S]


def _count(rows):
    traps = collections.Counter(e.get('src') for e in rows if e.get('e') == 'trap' and logdata.usable(e))
    return {'traps': dict(traps), 'rule_failures': sum(1 for e in rows if e.get('e') == 'rfail' and logdata.usable(e)),
            'gaps': snapshot_gaps(rows), 'ai_off': ai_off_periods(rows),
            'unusable_rows': sum(1 for e in rows if not logdata.usable(e))}


def cohort(launch):
    """(label, issues) of the run settings, from a launch record. `ffa4`: four factions, every seat on the mod, no forced
    exercise lever; `mixed`: some seats on vanilla AI. issues name what stops a run from being a plain free-for-all
    (unknown settings are an issue: never assumed). The label is NOT a comparison result; only `win` rows count."""
    if not launch:
        return 'unknown', ['settings unknown (no launch record)']
    setup = launch.get('setup') or {}
    issues = []
    if len(setup.get('factions') or []) != 4:
        issues.append('not a four-faction game')
    if setup.get('blocking') is not True or setup.get('blocked_victories') is None:
        issues.append('victory rules unknown')
    levers = [k for k, v in (setup.get('switches') or {}).items() if k != 'VANILLA_FACTIONS' and v not in (False, None, [], 1)]
    levers += list((setup.get('forced') or {}).keys())
    if setup.get('roleplay'):
        levers.append('roleplay')
    for key in ('start_resources', 'armies', 'faction_resources', 'constants', 'grant_developments'):
        if setup.get(key):
            levers.append(key)
    if setup.get('late_minutes'):
        levers.append('late_minutes')
    if levers:
        issues.append('exercise levers: ' + ', '.join(sorted(set(levers))))
    if launch.get('status') != 'bound':
        issues.append('stop reason / time cap unrecorded')
    mods = [f for f, c in (setup.get('controls') or {}).items() if c == 'mod']
    vanilla = [f for f, c in (setup.get('controls') or {}).items() if c == 'vanilla']
    label = 'mixed' if vanilla and mods else 'vanilla4' if vanilla else 'ffa4' if len(mods) == 4 else 'other'
    return label, issues


def session_record(rows, schema=None, launch=None, last_session=True, health=None):
    """classify() plus the damage of the same session: {**outcome, 'findings' (whole session), 'before_cut' (what the review
    reads), 'flags', 'clean', 'cohort', 'issues', 'engine_routes', 'planner_routes'}.
    flags: trap, rule_failure, gap, ambiguous_controls, bad_build (game exceptions in `health`), partial (censored as
    truncated), unusable_rows. `clean` is True when none is set. A censored `timeout` with no flag is clean: it just
    holds no reward."""
    match = (launch or {}).get('match') or {}
    routes = engine_routes(launch)
    out = classify(rows, schema, match.get('stop'), last_session, routes)
    reviewed = cut_rows(rows, out)
    whole, before = _count(rows), _count(reviewed)
    flags = []
    if before['traps']:
        flags.append('trap')
    if before['rule_failures']:
        flags.append('rule_failure')
    if before['gaps']:
        flags.append('gap')
    controls = {e['f'] for e in reviewed if e.get('e') == 'call' and str(e.get('fn', '')).endswith('set_isAI') and e.get('f') in FACTIONS}
    if any(to is None or to - frm > AI_OFF_SETUP_S for _, frm, to in before['ai_off']) or (out['participants'] and controls != set(out['participants'])):
        flags.append('ambiguous_controls')
    if isinstance(health, str) and health.startswith('HEALTH:'):
        flags.append('bad_build')
    if out['category'] == 'censored' and out['reason'] == 'truncated':
        flags.append('partial')
    if before['unusable_rows']:
        flags.append('unusable_rows')
    label, issues = cohort(launch)
    return dict(out, findings=whole, before_cut=before, flags=flags, clean=not flags, cohort=label, issues=issues,
                engine_routes=routes, planner_routes=planner_routes(reviewed))


# ---- archives ----------------------------------------------------------------------------------------------------------

def load_rows(path):
    """(prepared rows, drops, schema, inspection, sha256) of one archive: the rows of LOAD_KINDS and the AI-control calls,
    with `mod log`'s line numbering and session split. Sessions are split on the loaded rows' clock resets."""
    import aireport
    import logarchive
    path = Path(path)
    raw = path.read_bytes()
    inspection = logarchive.inspect_archive(path, raw)
    lines = raw.decode('utf-8', errors='replace').splitlines()
    want = tuple('AIMOD {e : %s,' % k for k in LOAD_KINDS)
    lines = [ln if any(w in ln for w in want) or ('AIMOD {e : call,' in ln and 'set_isAI' in ln) else '' for ln in lines]
    schema = logarchive.log_schema(path, inspection)
    rows = logdata.prepare(aireport.parse_lines(lines), schema)
    drops = collections.Counter('failed' if e.get('_parse') == 'failed' else 'salvaged' if e.get('_parse') == 'salvaged' else 'invalid'
                                for e in rows if not logdata.usable(e))
    return rows, dict(drops), schema, inspection, inspection['content_sha256']


def analyze_archive(path):
    """One record per archive: identity, provenance and one `session_record` per session (each with its `ref`)."""
    import logarchive
    rows, drops, schema, inspection, sha = load_rows(path)
    meta = inspection['metadata'] or {}
    launch = logarchive.launch_facts(inspection)
    by = split_sessions(rows)
    last = max(by) if by else None
    boots = meta.get('installed_boots') or {}
    tools = sorted({r.get('tool') for r in boots.values() if r.get('tool')})
    git = (launch or {}).get('git') or {}
    revision = git.get('revision')
    build = revision or (f'tool:{tools[0]}' if len(tools) == 1 else 'unknown')
    sessions = []
    for sid, srows in by.items():
        rec = session_record(srows, schema, launch, sid == last, meta.get('health') if sid == last else None)
        rec.update(session=sid, rows=len(srows), ref=ref(sha, sid, rec['line'], rec['g']) if rec['line'] else None,
                   cut_ref=ref(sha, sid, rec['cut_line'], rec['cut_g']) if rec['cut_line'] else None)
        sessions.append(rec)
    return {'path': str(path), 'sha256': sha, 'archive': inspection['status'], 'launch': (launch or {}).get('status', 'unknown'),
            'revision': revision, 'dirty': git.get('dirty'), 'build': build, 'drops': drops, 'sessions': sessions}


def tally(records):
    """Per revision (`build`: git revision, else `tool:<hash>`, else `unknown`): sessions by category, censor reasons and flags.
    records: analyze_archive results, already deduplicated. Every session counts, damaged or not."""
    out = {}
    for rec in records:
        t = out.setdefault(rec['build'], {'archives': 0, 'sessions': 0, 'categories': collections.Counter(),
                                          'censored': collections.Counter(), 'flags': collections.Counter(), 'clean': 0,
                                          'clean_wins': 0, 'dirty_archives': 0})
        t['archives'] += 1
        t['dirty_archives'] += bool(rec['dirty'])
        for s in rec['sessions']:
            t['sessions'] += 1
            t['categories'][s['category']] += 1
            if s['reason']:
                t['censored'][s['reason']] += 1
            t['flags'].update(s['flags'])
            t['clean'] += s['clean']
            t['clean_wins'] += s['clean'] and s['category'] == 'win' and s['cohort'] == 'ffa4' and not s['issues']
    return {k: {**v, 'categories': dict(v['categories']), 'censored': dict(v['censored']), 'flags': dict(v['flags'])}
            for k, v in sorted(out.items())}


def format_session(rec, s):
    cut = f" cut {s['cut_ref']}" if s['cut_ref'] else ''
    who = f" {s['victory']} {s['winner']}" if s['winner'] or s['victory'] else ''
    why = f" ({s['reason']})" if s['reason'] else ''
    return (f"{Path(rec['path']).name} s{s['session']}: {s['category']}{why}{who}{cut}"
            f" | flags {','.join(s['flags']) or '-'} | cohort {s['cohort']} | engine routes "
            f"{','.join(s['engine_routes']['enabled']) if s['engine_routes']['known'] else 'unknown'}"
            f" | planner {','.join(s['planner_routes']['considered']) or '-'}")


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('logs', nargs='+')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--tally', action='store_true', help='counts per revision instead of one line per session')
    args = ap.parse_args(argv[1:])
    import logarchive
    kept = logarchive.dedupe([Path(p) for p in args.logs])
    records = [analyze_archive(p) for p, _ in kept]
    for (p, dups), rec in zip(kept, records):
        rec['duplicates'] = [str(d) for d in dups]
    if args.json:
        print(json.dumps(tally(records) if args.tally else records, indent=1, default=str))
    elif args.tally:
        for build, t in tally(records).items():
            print(f"{build}: {t['archives']} archives, {t['sessions']} sessions, categories {t['categories']}, censored {t['censored']}, "
                  f"flags {t['flags']}, clean {t['clean']}, clean verified wins {t['clean_wins']}")
    else:
        for rec in records:
            for s in rec['sessions']:
                print(format_session(rec, s))
            if rec['duplicates']:
                print(f"  identical archives skipped: {len(rec['duplicates'])}")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
