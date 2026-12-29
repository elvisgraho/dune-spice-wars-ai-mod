"""Evidence-first match feedback from parsed AIMOD events. No game decisions live here.

Default output is bounded; detailed reports and raw events remain in aireport.
JSON uses the same analysis as text. Historical logs without IDs are explicitly
identified, and moving armies are never correlated by their coordinates.
"""
from collections import Counter, defaultdict
import math
import logdata
import scorecard
import pilotcheck
import strategyreview

LOW_DAMAGE_MIN_S = 60  # only judge completed, sustained attack windows
LOW_DAMAGE_MAX_PP = 1  # observed base HP loss, in percentage points

def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def time_of(event):
    # App seconds are not interchangeable with game seconds at x4 speed.
    return event['g'] if number(event.get('g')) else None


def clock(value):
    return '--:--' if value is None else f'{int(value // 60):02d}:{int(value % 60):02d}'


def label(entity):
    if not isinstance(entity, dict):
        return str(entity) if entity is not None else '?'
    return str(entity.get('p') or entity.get('k') or '?')


def target_key(entity):
    """Static targets can use their name/position in old logs; army tracking requires IDs."""
    if not isinstance(entity, dict):
        return str(entity)
    if number(entity.get('id')):
        return ('id', entity['id'])
    return (entity.get('o'), entity.get('k'), entity.get('p'), entity.get('x'), entity.get('y'))


def _click_target(row):
    """Only compare recorded destinations. A unit's own position is never its move destination."""
    if row['k'] == 'Move':
        if number(row.get('tx')) and number(row.get('ty')):
            return row['tx'], row['ty']
    elif row['k'] in ('ArmyFight', 'ArmySiege'):
        target = row.get('tgt')
        if isinstance(target, dict) and logdata.identity(target.get('id')):
            return target['id']
    return None


def _command_changed(old, new):
    """Compare successive accepted clicks. A moving target's position is not its identity."""
    attacks = ('ArmyFight', 'ArmySiege')
    if old['k'] == new['k'] == 'Move':
        # Compare from the second click's position. Ignore stops and small arrival corrections.
        a, b = _click_target(old), _click_target(new)
        p = new['a'].get('x'), new['a'].get('y')
        if a is None or b is None or not all(map(number, p)) or min(math.dist(a, p), math.dist(b, p)) <= 2:
            return False
        return (a[0] - p[0]) * (b[0] - p[0]) + (a[1] - p[1]) * (b[1] - p[1]) < 0
    if old['k'] == 'Move' or new['k'] == 'Move':
        return old['k'] in attacks or new['k'] in attacks
    if old['k'] not in attacks or new['k'] not in attacks:
        return False
    a, b = _click_target(old), _click_target(new)
    return a is not None and b is not None and a != b


def _closed_distance(old, new, destination):
    """Measure the actor's progress toward the original point, independent of target motion."""
    if old['k'] != 'Move':
        destination = old['tgt'].get('x'), old['tgt'].get('y')
    start, end = ((row['a'].get('x'), row['a'].get('y')) for row in (old, new))
    return (all(map(number, (*start, *end, *destination))) and
            math.dist(start, destination) - math.dist(end, destination) > 1)


def movement_samples(commands):
    """Measure distance closed by the next observed command. Missing samples are not stalls."""
    pending = {}
    stats = defaultdict(Counter)
    for row in commands:
        actor = row.get('a')
        at = time_of(row)
        if at is None or not isinstance(actor, dict) or not logdata.identity(actor.get('id')):
            continue
        key = row.get('f'), actor['id']
        previous = pending.pop(key, None)
        x, y = actor.get('x'), actor.get('y')
        located = number(x) and number(y)
        if previous and located:
            src, sent, tx, ty, initial = previous
            if 0 < at - sent <= 5:
                delta = initial - math.hypot(tx - x, ty - y)
                stats[src]['samples'] += 1
                stats[src]['distance_closed'] += delta
        if row.get('k') != 'Move' or not row.get('src') or not isinstance(row.get('result'), str):
            continue
        src = row['src']
        if row['result'] != 'Success':
            stats[src]['rejected'] += 1
            continue
        stats[src]['accepted'] += 1
        tx, ty = row.get('tx'), row.get('ty')
        if located and number(tx) and number(ty):
            pending[key] = src, at, tx, ty, math.hypot(tx - x, ty - y)
    return {src: dict(values) for src, values in sorted(stats.items())}


def lardah_exposure(rows):
    """Single validated match. Require a successful escape tied to an active Lardah siege."""
    active = set()
    exposed = defaultdict(set)
    for row in rows:
        oid = row.get('oid')
        if row.get('f') != 'Harkonnen' or not logdata.identity(oid):
            continue
        kind = row.get('e')
        if kind in ('order', 'stop', 'end'):
            active.discard(oid)
            target = row.get('tgt')
            if (kind == 'order' and row.get('act') == 'ArmySiege' and isinstance(target, dict)
                    and target.get('k') == 'Village' and target.get('p') == 'Lardah'):
                active.add(oid)
        elif (kind == 'dact' and oid in active and row.get('ph') == 4  # Engage
              and row.get('src') == 'worm.build_worm_flee' and row.get('k') == 'Move'
              and row.get('result') == 'Success' and logdata.identity(row['a'].get('id'))):
            exposed[oid].add(row['a']['id'])
    return {oid: sorted(armies) for oid, armies in sorted(exposed.items())}


WORM_TEST_KINDS = ('Regroup', 'Engage', 'Resupply')  # rules/wormtest.KINDS: what check-worm must cover
WORM_TEST_MIN = 3     # warned episodes per kind for coverage
WORM_WARN_S = 25      # s: a flee decision (wflee / wlet) or a death this soon after the spawn belongs to its episode
WORM_EPISODE_S = 60   # s: order fate, release moves and cancellations are read this long (or until the next spawn there)
WORM_RELEASE_SRC = 'worm.build_worm_release'


def _army_id(row):
    actor = row.get('a')
    return actor['id'] if isinstance(actor, dict) and logdata.identity(actor.get('id')) else None


def _worm_episode(spawn, later):
    """One `wtest` spawn and the rows after it in its window: the army's warning, its order's fate, release moves
    and the cancelled orders tied to the army (the flee's stop / vanilla re-issue churn)."""
    at, army, oid = time_of(spawn), _army_id(spawn), spawn.get('oid')
    own = [e for e in later if _army_id(e) == army]
    warn = next((e for e in own if e.get('e') in ('wflee', 'wlet') and time_of(e) - at <= WORM_WARN_S), None)
    eaten = next((e for e in own if e.get('e') == 'weaten' and time_of(e) - at <= WORM_WARN_S), None)
    fate = ('kept', None)
    for e in later:
        if not logdata.identity(oid) or e.get('oid') != oid:
            continue
        if e.get('e') in ('end', 'stop'):
            fate = ('end', e.get('why'))
            break
        if e.get('e') == 'phase' and e.get('to') != spawn.get('ph'):
            fate = ('phase', e.get('to'))
    worm_sends = [e for e in own if e.get('e') == 'dact' and str(e.get('src')).startswith('worm.')]
    linked = {oid} | {e.get('oid') for e in worm_sends}
    cancelled = {e['oid'] for e in later if e.get('e') in ('end', 'stop') and e.get('why') == 'Cancel'
                 and logdata.identity(e.get('oid')) and e['oid'] in linked}
    return {'session': spawn.get('_session', 1), 'game_s': at, 'faction': spawn.get('f'), 'army': army,
            'unit': spawn['a'].get('k'), 'kind': spawn.get('k'), 'oid': oid, 'phase': spawn.get('ph'),
            'warning': warn['e'] if warn else None, 'warning_s': time_of(warn) - at if warn else None,
            'eaten_s': time_of(eaten) - at if eaten else None, 'fate': fate[0], 'fate_detail': fate[1],
            'release_phases': [e.get('ph') for e in worm_sends if e.get('src') == WORM_RELEASE_SRC],
            'released': sum(e.get('e') == 'wrel' for e in own), 'cancelled_orders': len(cancelled)}


def worm_episodes(rows):
    """Worm-test episodes (rules/wormtest.py `wtest`) per session, totals by order kind and the coverage verdict:
    every WORM_TEST_KINDS kind needs WORM_TEST_MIN episodes whose army got a flee decision."""
    sessions = defaultdict(list)
    for row in rows:
        if not row.get('_validation_errors') and row.get('_parse', 'full') == 'full' and time_of(row) is not None:
            sessions[row.get('_session', 1)].append(row)
    episodes = []
    for _, events in sorted(sessions.items()):
        for p, spawn in enumerate(events):
            if spawn.get('e') != 'wtest' or _army_id(spawn) is None:
                continue
            at, later = time_of(spawn), []
            for e in events[p + 1:]:
                if time_of(e) - at > WORM_EPISODE_S or (e.get('e') == 'wtest' and _army_id(e) == _army_id(spawn)):
                    break
                later.append(e)
            episodes.append(_worm_episode(spawn, later))
    kinds = {kind: Counter() for kind in WORM_TEST_KINDS}
    for ep in episodes:
        c = kinds.setdefault(ep['kind'], Counter())
        c['episodes'] += 1
        c['warned'] += ep['warning'] is not None
        c[ep['warning'] or 'no_warning'] += 1
        c['eaten'] += ep['eaten_s'] is not None
        c['end_cancel' if ep['fate_detail'] == 'Cancel' and ep['fate'] == 'end' else ep['fate']] += 1
        c['release_moves'] += len(ep['release_phases'])
        c['release_outside_regroup'] += sum(ph != 3 for ph in ep['release_phases'])
        c['cancelled_orders'] += ep['cancelled_orders']
        c['max_cancelled_orders'] = max(c['max_cancelled_orders'], ep['cancelled_orders'])
    return {'episodes': episodes, 'kinds': {k: dict(c) for k, c in kinds.items()},
            'covered': all(kinds[k]['warned'] >= WORM_TEST_MIN for k in WORM_TEST_KINDS)}


def format_worm_episodes(report):
    out = [f'# Worm test: {len(report["episodes"])} episodes (warning within {WORM_WARN_S} s; rest within {WORM_EPISODE_S} s)',
           '  s time   faction    army                 kind      ph  warning       order        release  cancels']
    for ep in report['episodes']:
        warn = f'{ep["warning"]} +{ep["warning_s"]:.0f}s' if ep['warning'] else 'none'
        if ep['eaten_s'] is not None:
            warn += ' EATEN'
        order = ep['fate'] if ep['fate'] == 'kept' else f'{ep["fate"]} {ep["fate_detail"]}'
        rel = ','.join(str(ph) for ph in ep['release_phases']) or '-'
        army = f'#{ep["army"]} {ep["unit"] or ""}'
        out.append(f'  {ep["session"]} {clock(ep["game_s"])}  {ep["faction"]!s:10} {army:20} {ep["kind"]!s:9} '
                   f'{ep["phase"]!s:3} {warn:13} {order:12} {rel:8} {ep["cancelled_orders"]}')
    out.append('Totals (release phases: worm.build_worm_release moves; cancels: orders linked to the army ended Cancel)')
    for kind, c in report['kinds'].items():
        out.append(f'  {kind}: {c.get("episodes", 0)} episodes, warned {c.get("warned", 0)} (wflee {c.get("wflee", 0)}, '
                   f'wlet {c.get("wlet", 0)}), eaten {c.get("eaten", 0)} | order kept {c.get("kept", 0)}, '
                   f'phase change {c.get("phase", 0)}, end Cancel {c.get("end_cancel", 0)}, other end {c.get("end", 0)} | '
                   f'release moves {c.get("release_moves", 0)} ({c.get("release_outside_regroup", 0)} outside Regroup) | '
                   f'cancels {c.get("cancelled_orders", 0)} (max {c.get("max_cancelled_orders", 0)} per episode)')
    warned = ', '.join(f'{k} {report["kinds"][k].get("warned", 0)}' for k in WORM_TEST_KINDS)
    out.append(f'COVERED: warned episodes {warned}' if report['covered'] else
               f'INCONCLUSIVE: warned episodes {warned}; need {WORM_TEST_MIN} per kind')
    return '\n'.join(out)


GOAL_ENDS = ('expired', 'invalid', 'done', 'holdend')  # holdend ends the Authority hold only


def goal_outcomes(rows):
    """What became of each external goal (docs/TESTBED.md `gack` / `gfx`), the steerer's read-back. One entry per
    faction and revision: its ack (accepted or rejected and why), how long it was progressing (`gfx` boost / lead /
    wait rows: first and last game s, count), and its outcome: `rejected`, `expired` (the game ended it past expiry),
    `invalid` (its village went), `holdend` (the Authority hold gave up), `done` (the game's capture verdict,
    falling back to observed ownership in old logs) or `held` (none of those by the log end).
    Villages are matched by id. Adviser rules have separate episodes in the roleplay scorecard."""
    goals, owner = {}, {}
    for e in sorted((e for e in rows if time_of(e) is not None), key=time_of):
        for key in ('tgt', 'mission', 's'):
            ent = e.get(key)
            if isinstance(ent, dict) and ent.get('k') == 'Village' and number(ent.get('id')):
                owner[ent['id']] = ent.get('o')
        kind = e.get('e')
        if kind not in ('gack', 'gfx') or e.get('op') == 'rules' or not number(e.get('rev')):
            continue
        entry = goals.setdefault((e.get('f'), e['rev']), {'faction': e.get('f'), 'rev': e['rev'], 'ack': None,
                                                          'kind': None, 'target': None, 'expires': None,
                                                          'progress': Counter(), 'first_game_s': None,
                                                          'last_game_s': None, 'end': None})
        if kind == 'gack':
            if entry['ack'] is None:
                entry['ack'] = e.get('status') if e.get('status') != 'rejected' else f"rejected:{e.get('why')}"
                entry['kind'], entry['target'], entry['expires'] = e.get('kind'), e.get('tgt'), e.get('exp')
                entry['owner_at_ack'] = owner.get(e.get('tgt'))
            continue
        status = e.get('st')
        if status in GOAL_ENDS:
            if entry['end'] in (None, 'holdend'):
                entry['end'] = status
        else:
            entry['progress'][status] += 1
        entry['first_game_s'] = time_of(e) if entry['first_game_s'] is None else entry['first_game_s']
        entry['last_game_s'] = time_of(e)
    out = []
    for entry in sorted(goals.values(), key=lambda g: (str(g['faction']), g['rev'])):
        accepted = entry['ack'] == 'accepted'
        entry['outcome'] = (entry['end'] if entry['end'] else
                            'done' if (accepted and entry['kind'] == 'capture' and entry['owner_at_ack'] != entry['faction']
                                       and owner.get(entry['target']) == entry['faction']) else
                            'held' if accepted else 'rejected')
        entry['progress'] = dict(entry['progress'])
        out.append(entry)
    return out


def cost_summary(events):
    """The `cost` rows (rules/cost.py, one per 60 game s) summed per section: total ms, calls and the share of the real
    time they span, over the whole match and over its last third (the slideshow grows late). None without a row.
    Sections nest (see rules/cost.py), so the shares do not add up."""
    rows = sorted((e for e in events if e.get('e') == 'cost' and not e['_validation_errors']
                   and e.get('_parse', 'full') == 'full' and isinstance(e.get('a'), list)
                   and number(e.get('t')) and number(e.get('g'))), key=lambda e: e['t'])
    if not rows:
        return None

    def total(window):
        out = {}
        for e in window:
            for x in e['a']:
                if isinstance(x, dict) and number(x.get('us')) and number(x.get('n')):
                    cur = out.setdefault(x.get('s'), [0.0, 0.0])
                    cur[0] += x['us'] / 1000.0
                    cur[1] += x['n']
        return out

    third = len(rows) * 2 // 3
    late = rows[third:]
    after = rows[max(third - 1, 0)]  # the row before the window closed the window before it: its real span starts there
    span = rows[-1]['t'] - rows[0]['t']
    late_span = rows[-1]['t'] - after['t']
    whole, last = total(rows), total(late)
    return {'rows': len(rows), 'real_s': span, 'game_s': rows[-1]['g'] - rows[0]['g'], 'late_real_s': late_span,
            'sections': [{'section': s, 'ms': v[0], 'calls': v[1], 'share': v[0] / 1000.0 / span if span > 0 else None,
                          'late_share': last.get(s, [0.0])[0] / 1000.0 / late_span if late_span > 0 else None}
                         for s, v in sorted(whole.items(), key=lambda kv: -kv[1][0])]}


def format_cost(cost, limit=14):
    """Lines of `mod log` for cost_summary: the top sections by total ms."""
    if not cost:
        return []
    def pct(x):
        return '  -  ' if x is None else f'{100 * x:5.1f}%'
    speed = cost['game_s'] / cost['real_s'] if cost['real_s'] > 0 else 0
    out = [f'\nCost of our code (rules/cost.py, {cost["rows"]} rows): {cost["real_s"]:.0f} real s, {cost["game_s"]:.0f} game s '
           f'(x{speed:.1f}); top sections by total ms, share of real time (inclusive: sections nest):']
    for s in cost['sections'][:limit]:
        avg = 1000 * s['ms'] / s['calls'] if s['calls'] else 0
        out.append(f'  {s["section"]:<34} {s["ms"]:>9.0f} ms {pct(s["share"])} late {pct(s["late_share"])} '
                   f'{s["calls"]:>9.0f} calls {avg:6.1f} us/call')
    return out


def strategy_section(rows, session, source_sha256=None, cache_dir=None, schema=None, launch=None, last_session=True):
    """The versioned `strategy` section of one session's report (tools/strategyreview.py): the short review and the
    figures behind it; the full review (timeline, pending events, episodes) is the cache file named in `cache`. It reads
    the session's full prepared rows, never the display filters. It is strategy, not health: nothing here is a finding
    and `failed_validation` never looks at it. With source_sha256 the review is cached by content hash, session and
    analyzer version; without one (a log with no archive hash) it is computed and not stored."""
    try:
        if source_sha256:
            cache = cache_dir or strategyreview.CACHE_DIR
            rev = strategyreview.cached_review(rows, source_sha256, session, cache, schema, launch, last_session)
            path = str(strategyreview.cache_file(cache, source_sha256, session))
        else:
            rev, path = strategyreview.review(rows, session, None, schema, launch, last_session), None
    except Exception as exc:  # an analyzer defect must not take the health report down with it
        return {'version': strategyreview.ANALYZER_VERSION, 'available': False, 'error': f'{type(exc).__name__}: {exc}'}
    if not rev['available']:
        out = {'version': rev['analyzer_version'], 'available': False, 'result': rev['result'], 'coverage': rev['coverage']}
        if rev.get('combat'):
            out['combat'] = rev['combat']
        return out
    return {'version': rev['analyzer_version'], 'available': True, 'cache': path, 'result': rev['result'],
            'coverage': rev['coverage'], 'counts': rev['counts'], 'short': strategyreview.short(rev),
            'factions': {f: {k: d[k] for k in ('finish', 'limit', 'plan', 'obstacle', 'next_observed', 'never_attacked', 'raids', 'cost',
                                                'attack_orders', 'confirmed_effects', 'evidence_lines')} for f, d in rev['factions'].items()},
            'turning_points': strategyreview.pick_chains(rev['chains']), 'comparison': rev['comparison'],
            'push': rev.get('push'), 'combat': rev.get('combat'), 'context': rev.get('context'), 'pilot': pilotcheck.check(rows, launch),
            'next_experiment': rev['next_experiment'], 'sections': rev['sections']}


def analyze(events, faction=None, event_kinds=None, crumbs=None, entity=None, order=None, session=None, schema=None,
            prepared=None, source_sha256=None, launch=None):
    """prepared: logdata.prepare(events, schema) when the caller already has it (it walks every row; pass it, don't redo).
    source_sha256: the archive's content hash; with it each session's strategy review is cached (work/reports/strategy).
    launch: the archive's launch record (logarchive.launch_facts), which tells why a match without a win row ended."""
    if prepared is None:
        prepared = logdata.prepare(events, schema)
    available = logdata.sessions(prepared)
    all_sessions = len(available)
    last_session = max(available, default=1)
    if session is not None:
        if session not in available:
            raise ValueError(f'session {session} is not present; available sessions: {available}')
        available = [session]
    reports = []
    for sid in available or [1]:
        rows = [e for e in prepared if e['_session'] == sid]
        report = _single_report(rows, faction, event_kinds, crumbs if all_sessions <= 1 else None,
                                entity=entity, order=order, launch=launch)
        report['session'] = sid
        report['strategy'] = strategy_section(rows, sid, source_sha256, None, schema, launch, sid == last_session)
        reports.append(report)
    if len(reports) == 1:
        return reports[0]
    return {'schema_version': 2, 'multiple_sessions': True, 'sessions': reports,
            'coverage': {'input_events': len(prepared), 'validation': logdata.audit(prepared)},
            'scope': {'faction': faction, 'events': event_kinds, 'entity': entity, 'order': order}}


def _single_report(events, faction=None, event_kinds=None, crumbs=None, entity=None, order=None, launch=None):
    selected = [e for e in events if logdata.matches(e, faction, event_kinds, entity, order)]
    valid_selected = [e for e in selected if not e['_validation_errors'] and e.get('_parse', 'full') == 'full']
    timed = [e for e in valid_selected if time_of(e) is not None]
    timed.sort(key=time_of)
    start, end = (time_of(timed[0]), time_of(timed[-1])) if timed else (None, None)
    quality = Counter(e.get('_parse', 'full') for e in events)
    counts = Counter(e.get('e', '?') for e in selected)
    byte_counts = Counter()
    for e in selected:
        byte_counts[e.get('e', '?')] += e.get('_bytes', 0)
    findings = []

    def finding(kind, severity, rows, message, fac=None):
        times = [time_of(e) for e in rows if time_of(e) is not None]
        entry = {'kind': kind, 'severity': severity, 'faction': fac, 'count': len(rows),
                         'first_game_s': min(times) if times else None,
                         'last_game_s': max(times) if times else None,
                         'source_lines': [e['_line'] for e in rows[:3] if e.get('_line') is not None], 'message': message}
        findings.append(entry)
        return entry

    damaged = [e for e in events if e.get('_parse') in ('failed', 'salvaged')]
    if damaged:
        finding('parse_quality', 'warning', damaged,
                f'{quality["failed"]} unreadable and {quality["salvaged"]} partially recovered events; inspect raw source lines')
    invalid = defaultdict(list)
    for e in events:
        if e['_validation_errors']:
            invalid[(e.get('e'), tuple(e['_validation_errors']))].append(e)
    for (kind, errors), rows in invalid.items():
        finding('invalid_telemetry', 'error' if kind in ('rfail', 'trap') else 'warning', rows,
                f'{kind}: {"; ".join(errors)}; excluded from behavioral metrics')
    missing_game_clock = [e for e in events if e.get('e') in logdata.CONTRACTS and e.get('e') != 'call'
                          and e.get('_parse', 'full') == 'full' and not e['_validation_errors']
                          and time_of(e) is None]
    if missing_game_clock:
        finding('missing_game_clock', 'warning', missing_game_clock,
                'game clock missing; app seconds retained in exports but excluded from game-time metrics')
    failures = defaultdict(list)
    for e in selected:
        if e['_validation_errors']:
            continue
        if e.get('e') in ('rfail', 'trap'):
            key = (e['e'], e.get('f'), e.get('r') or e.get('src'), e.get('at'), str(e.get('err', ''))[:120])
            failures[key].append(e)
    for (kind, fac, rule, at, error), rows in failures.items():
        location = f'step {at}'
        if number(at) and crumbs is not None and 0 <= int(at) < len(crumbs):
            location = crumbs[int(at)]
        finding(kind, 'error', rows, f'{rule}: {error or location}', fac)

    disabled, control_windows = {}, []
    controls = [e for e in timed if e.get('e') == 'call' and str(e.get('fn', '')).endswith('set_isAI')]
    for e in controls:
        on = e.get('r') if isinstance(e.get('r'), bool) else e.get('a1')
        if not isinstance(on, bool):
            continue
        fac = e.get('f')
        if not on and fac not in disabled:
            disabled[fac] = e
        elif on and fac in disabled:
            first = disabled.pop(fac)
            control_windows.append({'faction': fac, 'start_game_s': time_of(first),
                                    'end_game_s': time_of(e), 'source': first.get('src')})
            if time_of(e) - time_of(first) >= 30:
                finding('ai_off', 'warning', [first, e], 'AI was disabled for at least 30 game seconds', fac)
    for fac, first in disabled.items():
        control_windows.append({'faction': fac, 'start_game_s': time_of(first), 'end_game_s': None,
                                'source': first.get('src')})
        finding('ai_off', 'warning', [first], 'AI is still disabled at the end of the observed log', fac)

    # End callbacks can repeat. New logs deduplicate by actual order identity;
    # old logs use target/action/time and explicitly report that limitation.
    per_faction = defaultdict(Counter)
    seen_end = set()
    waiting, fast, operation_failures = defaultdict(list), defaultdict(list), defaultdict(list)
    latest_stop = {}
    for e in logdata.order_timeline(timed):
        fac, kind, at = e.get('f'), e.get('e'), time_of(e)
        if fac:
            per_faction[fac]  # include observed factions even before they issue orders
        military = str(e.get('type', '')).startswith('Military')
        if kind == 'order' and military:
            per_faction[fac]['order_attempts'] += 1
        if logdata.refused_order(e):
            continue  # no new order to replace a cancelled one
        if kind == 'end' and military:
            identity = ('id', e['oid']) if number(e.get('oid')) else (
                'legacy', fac, target_key(e.get('tgt')), e.get('sa'), round(at, 1))
            if identity not in seen_end:
                seen_end.add(identity)
                per_faction[fac]['end_' + str(e.get('why'))] += 1
        if kind == 'odead':
            per_faction[fac]['removal_rows'] += 1  # includes expiring temporary armies; not confirmed kills
        if kind == 'hunt' and e.get('act') == 'start' and e.get('ok') in (True, 'true'):
            per_faction[fac]['hunt_starts'] += 1
        if kind == 'opcast':
            per_faction[fac]['operation_casts'] += 1
        if kind == 'opfail':
            operation_failures[(fac, e.get('op'), e.get('r'))].append(e)
        order_key = (fac, str(e.get('type', '')).split('(')[0], target_key(e.get('tgt')), e.get('sa'))
        if kind == 'stop' and e.get('why') == 'Cancel':
            latest_stop[order_key] = (at, e.get('oid'))
            if e.get('ph') == 1:
                waiting[order_key].append(e)
        elif kind == 'order' and order_key in latest_stop:
            stopped_at, stopped_oid = latest_stop.pop(order_key)
            # the same oid is the addOrder call's own row (logged after the call returned), not a new order
            if 0 <= at - stopped_at <= 2 and not (number(stopped_oid) and e.get('oid') == stopped_oid):
                fast[order_key].append(e)
    for key, rows in waiting.items():
        if len(rows) >= 20:
            finding('waiting_cancel', 'warning', rows, f'{key[1]} repeatedly cancelled in Waiting at {label(rows[0].get("tgt"))}', key[0])
    for key, rows in fast.items():
        if len(rows) >= 10:
            finding('order_churn', 'warning', rows, f'{key[1]} cancelled and reissued on the same target within 2 seconds', key[0])
    for (fac, op, reason), rows in operation_failures.items():
        if len(rows) >= 3:
            from aireport import _ereason
            finding('operation_refused', 'warning', rows, f'{op} repeatedly refused, reason {_ereason(reason)}', fac)

    # Command conflict detection is exact only with stable actor IDs. Legacy
    # position snapshots are deliberately not merged into guessed army tracks.
    last_command = {}
    conflict_pairs = Counter()
    repeats = Counter()
    approach_repeats = Counter()
    conflicts = defaultdict(list)
    capture_conflicts = defaultdict(list)
    invalid_resumes = []
    command_sources = Counter()
    # logs with `capyield` rows: tasks._observe_capture takes a campaign member out of a Patrol / Discovery order
    # (AIOrder type index 5 / 6) in the same pass that logs its `capconflict`, so only one still held by a Military
    # order is an overlap; older logs keep every row
    yields = any(e.get('e') == 'capyield' for e in timed)
    for e in timed:
        if e.get('e') == 'capconflict' and not (yields and e.get('ot') in (5, 6)):
            capture_conflicts[e.get('f')].append(e)
        if e.get('e') != 'dact':
            continue
        if e.get('src') == 'worm.build_worm_release' and e.get('ph') is not None and e['ph'] != 3:
            invalid_resumes.append(e)
        command_sources[(e.get('f'), e.get('src') or 'vanilla micro')] += 1
        actor = e.get('a')
        if e.get('result') != 'Success' or not isinstance(actor, dict) or not logdata.identity(actor.get('id')):
            continue
        key, at = (e.get('f'), actor['id']), time_of(e)
        old = last_command.get(key)
        last_command[key] = e
        # Include the five-second campaign pass and handoffs between command writers.
        if old and at - time_of(old) <= 5.1 and old['k'] == e['k']:
            destination = _click_target(e)
            if destination is not None and destination == _click_target(old):
                if at - time_of(old) <= 2.1 and old.get('src') == e.get('src'):
                    repeats[key[0], key[1], e.get('src') or 'micro', e['k']] += 1
                if at > time_of(old) and _closed_distance(old, e, destination):
                    approach_repeats[key[0], old.get('src') or 'micro', e.get('src') or 'micro', e['k']] += 1
        if old and at - time_of(old) <= 0.5 and _command_changed(old, e):
            conflicts[key].append(e)
            before, after = (f"{row.get('src') or 'micro'} {row['k']}" for row in (old, e))
            conflict_pairs[key[0], before, after] += 1
    if invalid_resumes:
        finding('worm_resume_phase', 'error', invalid_resumes, 'Worm recovery attempted outside Regroup')
    for fac, rows in capture_conflicts.items():
        finding('capture_overlap', 'warning', rows,
                'Military order overlaps a recent campaign capture assignment. Check priority and objective.', fac)
    for (fac, uid), rows in conflicts.items():
        if len(rows) >= 3:
            finding('command_conflict', 'warning', rows,
                    f'army #{int(uid)} switches target or alternates movement and attack within 0.5 seconds', fac)

    campaigns = {}
    for e in timed:
        # base life percent: a `bcp` row's raw `life` / `lifemax`; any other act's `hp` is the base's percent, except `skip`
        # (the skipped ARMY's life) and `kitend` (older logs: the wave's lost base share)
        if e.get('e') != 'bcamp' or e.get('act') in ('kitend', 'skip') or not isinstance(e.get('tgt'), dict):
            continue
        life, lifemax = e.get('life'), e.get('lifemax')
        hp = 100.0 * life / lifemax if number(life) and number(lifemax) and lifemax > 0 else e.get('hp')
        if not number(hp):
            continue
        key, at = target_key(e['tgt']), time_of(e)
        c = campaigns.setdefault(key, {'target': label(e['tgt']), 'owner': e['tgt'].get('o'), 'first_hp': None,
                                       'last_hp': None, 'min_hp': None, 'go_windows': [], 'active': None})
        if number(hp):
            if c['first_hp'] is None:
                c['first_hp'] = hp
            c['last_hp'] = hp
            c['min_hp'] = min(c['min_hp'], hp) if c['min_hp'] is not None else hp
        if e.get('act') == 'phase' and e.get('to') == 2 and c['active'] is None:
            c['active'] = {'start_game_s': at, 'end_game_s': None, 'start_hp': hp, 'min_hp': hp,
                           'start_line': e.get('_line'), 'end_line': None}
            c['go_windows'].append(c['active'])
        if c['active'] is not None:
            if number(hp):
                previous = c['active']['min_hp']
                c['active']['min_hp'] = min(previous, hp) if number(previous) else hp
            if e.get('act') == 'phase' and e.get('to') != 2:
                c['active']['end_game_s'] = at
                c['active']['end_line'] = e.get('_line')
                c['active'] = None
    for c in campaigns.values():
        c.pop('active')
        for window in c['go_windows']:
            window['damage_percentage_points'] = (max(0, window['start_hp'] - window['min_hp'])
                if number(window['start_hp']) and number(window['min_hp']) else None)
            if (window['end_game_s'] is not None
                    and window['end_game_s'] - window['start_game_s'] >= LOW_DAMAGE_MIN_S
                    and number(window['damage_percentage_points'])
                    and window['damage_percentage_points'] <= LOW_DAMAGE_MAX_PP):
                row = {'g': window['end_game_s'], '_line': window['end_line']}
                entry = finding('base_low_damage', 'warning', [row],
                                f'{c["target"]}: sustained attack ended with only '
                                f'{window["damage_percentage_points"]} percentage points of observed base damage')
                entry['first_game_s'] = window['start_game_s']
                entry['source_lines'] = [line for line in (window['start_line'], window['end_line']) if line is not None]
    micro = [e for e in valid_selected if e.get('e') == 'micro']
    actors = [e for e in valid_selected if e.get('e') == 'dact']
    actor_ids = sum(isinstance(e.get('a'), dict) and logdata.identity(e['a'].get('id')) for e in actors)
    order_rows = [e for e in valid_selected if e.get('e') in ('order', 'end', 'phase', 'stop')
                  and not logdata.refused_order(e)]
    order_ids = sum(logdata.identity(e.get('oid')) for e in order_rows)
    correlation = ('unavailable' if not order_rows else 'ids' if order_ids == len(order_rows)
                   else 'mixed ids/legacy heuristic' if order_ids else 'legacy target/time heuristic')
    findings.sort(key=lambda f: (f['severity'] != 'error', -f['count']))
    return {'schema_version': 2, 'scope': {'faction': faction, 'events': sorted(event_kinds) if event_kinds else None,
                                         'entity': entity, 'order': order},
            'coverage': {'input_events': len(events), 'selected_events': len(selected), 'first_game_s': start,
                         'last_game_s': end, 'parse': dict(quality),
                         'micro_observation': 'changes' if micro and all(e.get('mode') == 'changes' for e in micro) else 'legacy/all/unknown',
                         'stable_actor_ids': actor_ids == len(actors) and bool(actors),
                         'actor_ids': {'available': actor_ids, 'total': len(actors)},
                         'order_correlation': correlation, 'order_ids': {'available': order_ids, 'total': len(order_rows)},
                         'validation': logdata.audit(events), 'missing_game_clocks': len(missing_game_clock)},
            'cost': cost_summary(events),
            'goals': goal_outcomes(valid_selected), 'livecheck': scorecard.livecheck(valid_selected, launch, events),
            'event_counts': dict(counts), 'event_bytes': dict(byte_counts),
            'factions': [{'name': f, **dict(c), 'end_reasons': {k[4:]: n for k, n in c.items() if k.startswith('end_')}}
                         for f, c in sorted(per_faction.items(), key=lambda pair: str(pair[0]))],
            'campaigns': list(campaigns.values()), 'findings': findings,
            'movement_samples': movement_samples(e for e in timed if e.get('e') == 'dact')
                                if not (event_kinds or order) else {},
            'ai_control_observed': bool(controls), 'ai_off_windows': control_windows,
            'command_conflicts': [{'faction': f, 'before': a, 'after': b, 'count': n}
                                  for (f, a, b), n in conflict_pairs.most_common()],
            'command_repeats': [{'faction': f, 'army': uid, 'source': src, 'action': action, 'count': n}
                                for (f, uid, src, action), n in repeats.most_common()],
            'approach_repeats': [{'faction': f, 'before': a, 'after': b, 'action': action, 'count': n}
                                 for (f, a, b, action), n in approach_repeats.most_common()],
            'command_sources': [{'faction': f, 'source': s, 'attempts': n} for (f, s), n in command_sources.most_common()]}


def failed_validation(report):
    if report.get('multiple_sessions'):
        return any(failed_validation(child) for child in report['sessions'])
    c = report['coverage']
    return bool(c['parse'].get('failed', 0) or c['parse'].get('salvaged', 0)
                or c['validation']['invalid_events'] or c['missing_game_clocks']
                or any(f['severity'] == 'error' for f in report['findings']))


def format_strategy(section):
    """The short strategy review as text lines. A separate block: a strategic reading is never a health finding."""
    if not section:
        return []
    if not section.get('available'):
        out = ['\nStrategy (not health): ' + (section.get('error') or 'no four-player race rows in this session')]
        if section.get('combat') and (section['combat'].get('openings') or section['combat'].get('outcomes')):
            import combatreview
            out.extend('  ' + x for x in combatreview.format_short_lines(section['combat']))
        return out
    s = section['short']
    out = ['\nStrategy review (offline reading of the rows; not health, never affects --strict; el/es/elr/kd/fin/eta are forecasts):',
           '  ' + s['result']]
    out.extend('  ' + x for x in s['factions'])
    out.extend('  ' + x for x in s.get('push', []))
    out.extend('  ' + x for x in s.get('ledger', []))
    out.extend('  ' + x for x in s.get('combat', []))
    out.extend(f'  Pair {x}' for x in s.get('pairs', []))
    out.extend(f'  Turning point {i}: {x}' for i, x in enumerate(s['turning_points'], 1))
    out.extend('  ' + x for x in (s['windows'], *s.get('window_list', []), s['comparison'], s['next']))
    if section.get('pilot'):
        out.append('  Pilot check (launch record against the log; boots need the archive metadata: python tools/pilotcheck.py <archive>):')
        out.extend('  ' + x for x in pilotcheck.format_check(section['pilot']))
    if section.get('cache'):
        out.append(f'  Full review: {section["cache"]}')
    return out


def format_strategy_details(section):
    """The full push-to-victory lines, bad-action ledger entries, and combat outcomes (`mod log --details`)."""
    import combatreview
    import strategypush
    if not section:
        return []
    out = []
    if section.get('available') and section.get('push'):
        out.extend(['', *strategypush.detail_lines(section['push'])])
    if section.get('combat'):
        out.extend(['', *combatreview.format_detail_lines(section['combat'])])
    return out


def format_feedback(report, limit=8):
    if report.get('multiple_sessions'):
        out = ['# Multiple log sessions detected; match-local IDs are analyzed separately.']
        for child in report['sessions'][:4]:
            out.append(f'\nSession {child["session"]}')
            out.append(format_feedback(child, limit=3))
        if len(report['sessions']) > 4:
            out.append('Further sessions are in --json; use --session N to inspect one.')
        return '\n'.join(out)
    c = report['coverage']
    out = [f'# AI feedback: {c["selected_events"]:,} events, {clock(c["first_game_s"])}-{clock(c["last_game_s"])}',
           f'Coverage: parse {c["parse"]}; core contracts {c["validation"]["checked_events"]}/{c["input_events"]} checked; '
           f'invalid={c["validation"]["invalid_events"]}; micro={c["micro_observation"]}',
           f'Identity: orders {c["order_ids"]["available"]}/{c["order_ids"]["total"]} ({c["order_correlation"]}); '
           f'actors {c["actor_ids"]["available"]}/{c["actor_ids"]["total"]}']
    if any(report['scope'].values()):
        out.append(f'Scope: {report["scope"]}')
    if not c['selected_events']:
        out.append('No matching AIMOD events. Check the testbed and selected filters.')
        return '\n'.join(out)
    findings = report['findings']
    shown = [f for f in findings if f['severity'] == 'error']
    shown += [f for f in findings if f['severity'] != 'error'][:limit]
    out.append('\nFindings:')
    if not findings:
        out.append('  No configured failure patterns detected. This is not a verdict on AI quality.')
    for f in shown:
        where = f'{f["faction"]} ' if f['faction'] else ''
        around = f' | --around {clock(f["first_game_s"])}' if f['first_game_s'] is not None else ''
        out.append(f'  {f["severity"].upper()} {where}{f["message"]} x{f["count"]} '
                   f'[{clock(f["first_game_s"])}-{clock(f["last_game_s"])}; lines {f["source_lines"]}]{around}')
    if len(shown) < len(findings):
        out.append(f'  {len(findings) - len(shown)} more groups in --json.')
    out.append('\nOutcomes: orders=attempts; ends=Success/Cancel/Fail/Other; removals include expired temporaries')
    for f in report['factions']:
        other = sum(n for reason, n in f['end_reasons'].items() if reason not in ('Success', 'Cancel', 'Fail'))
        out.append(f'  {f["name"]}: orders {f.get("order_attempts", 0)}, ends '
                   f'{f.get("end_Success", 0)}/{f.get("end_Cancel", 0)}/{f.get("end_Fail", 0)}/{other}, '
                   f'removals {f.get("removal_rows", 0)}, hunts {f.get("hunt_starts", 0)}, ops {f.get("operation_casts", 0)}')
    for campaign in report['campaigns']:
        out.append(f'\nCampaign {campaign["target"]}: HP {campaign["first_hp"]}->{campaign["last_hp"]}%, '
                   f'min {campaign["min_hp"]}%, {len(campaign["go_windows"])} observed attack windows')
        for window in campaign['go_windows'][-4:]:
            end = clock(window['end_game_s']) if window['end_game_s'] is not None else 'open at log end'
            out.append(f'  {clock(window["start_game_s"])}-{end}: damage {window["damage_percentage_points"]} percentage points')
    for g in report.get('goals', []):
        out.append(f'  goal {g["faction"]} rev {g["rev"]} {g["kind"]} {g["target"]}: {g["ack"]}, {g["outcome"]}'
                   f' {g["progress"]} {clock(g["first_game_s"])}-{clock(g["last_game_s"])}')
    if report.get('livecheck'):
        out.append('\nLive checks (progress.md; counts only, `--score` repeats them):')
        out.extend('  ' + x for x in report['livecheck'])
    out.append('\nCommand attempts by source:')
    for row in report['command_sources'][:6]:
        out.append(f'  {row["faction"]}: {row["source"]} {row["attempts"]}')
    if report.get('command_conflicts'):
        out.append('  Most frequent accepted command switch within 0.5 s per faction:')
        shown_factions = set()
        for row in report['command_conflicts']:
            if row['faction'] not in shown_factions:
                out.append(f'    {row["faction"]}: {row["before"]} -> {row["after"]} x{row["count"]}')
                shown_factions.add(row['faction'])
    for row in report.get('approach_repeats', [])[:3]:
        out.append(f'  Repeated while closing within 5.1 s ({row["faction"]}) {row["action"]} '
                   f'{row["before"]} -> {row["after"]} x{row["count"]}')
    if not c['stable_actor_ids']:
        out.append(f'  Actor IDs {c["actor_ids"]["available"]}/{c["actor_ids"]["total"]}: '
                   'per-army command conflicts cannot be established for unidentified records.')
    top = sorted(report['event_bytes'].items(), key=lambda item: -item[1])[:4]
    out.append('\nLargest log contributors: ' + ', '.join(f'{kind} {size / 1e6:.2f} MB' for kind, size in top))
    out.extend(format_cost(report.get('cost')))
    out.extend(format_strategy(report.get('strategy')))
    out.append('Inspect with --around MM:SS --event KIND, --details, --score or --raw; --json includes every finding.')
    out.append('Pattern findings are not a verdict on AI quality.')
    return '\n'.join(out)
