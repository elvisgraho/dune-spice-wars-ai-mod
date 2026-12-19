"""Aggregation of cached strategy reviews (docs/STRATEGY-FEEDBACK.md 6): recurring bad actions and push-to-victory numbers per
group of scenario, build, opposition, faction, seat, phase and route, with affected matches / eligible matches.

Input: reviews as `strategyreview.load_cached` returns them (one per archive hash and session, so a rerun never double counts).
Output is a description, never a ranking: groups are sorted by key, never by value, and there is no strength score.
A match is eligible for a faction when its review carries a push record with that faction; a match is affected by a kind when
its ledger holds at least one entry of that kind for the faction. Rows that disagree on a dimension are not merged: the
dimension value is part of the group key, and an unknown value stays `unknown`.
"""
from collections import Counter, defaultdict
from statistics import median

DIMS = ('scenario', 'build', 'opposition', 'faction', 'seat', 'phase', 'route')
COMBAT_DIMS = DIMS + ('opening_type', 'outcome_class')
PHASES = ('attrition', 'muster', 'go', 'regroup')


def _opposition(ctx):
    c = (ctx or {}).get('opposition') or {}
    return (ctx or {}).get('cohort') or ('unknown' if not c else '/'.join(sorted(set(c.values()))))


def faction_rows(rev):
    """One record per faction of one review: its dimensions, bad-action kinds, push numbers."""
    push = rev.get('push')
    if not push:
        return []
    ctx = rev.get('context') or {}
    out = []
    for f, d in push['faction'].items():
        fin = (rev.get('factions', {}).get(f) or {}).get('finish') or {}
        v = d.get('vs_leader') or {}
        ph = v.get('campaign_max_phase')
        kinds = Counter(e['kind'] for e in push['ledger'].get(f, ()))
        eps = [e for e in rev.get('episodes', ()) if e.get('faction') == f and e.get('objective') != 'lead']
        out.append({
            'windows': len(eps), 'assessed_windows': sum(e['label'] != 'unknown' for e in eps),
            'feasible_windows': sum(e['label'] == 'supported' for e in eps), 'blocked_windows': sum(e['label'] == 'blocked' for e in eps),
            'unknown_windows': sum(e['label'] == 'unknown' for e in eps), 'villages_taken': len(v.get('villages_taken') or ()),
            'session': (rev.get('source_sha256') or '?')[:10] + f'-s{rev.get("session")}',
            'seed': ctx.get('seed'), 'faction': f, 'is_leader': bool(d.get('leader')),
            'scenario': ctx.get('scenario') or 'unknown', 'build': (ctx.get('build') or 'unknown')[:10],
            'opposition': _opposition(ctx), 'seat': 'slot' if ctx.get('seat') == f else 'other' if ctx.get('seat') else 'unknown',
            'phase': PHASES[int(ph)] if ph is not None and 0 <= int(ph) < len(PHASES) else ('leader' if d.get('leader') else 'none'),
            'route': fin.get('route') or 'unknown', 'kinds': dict(kinds), 'flags': list((rev.get('result') or {}).get('flags') or ()),
            'gain_window': (d.get('heg') or {}).get('gain_window'), 'window': push.get('window') is not None,
            'useful_window': v.get('useful_actions_window'), 'raids_window': v.get('raids_started_window'),
            'base_life_taken': v.get('base_life_taken'), 'leader_h_removed': v.get('leader_h_removed'),
            'refused_to_fund': v.get('funding_refused'), 'fp_refused': len((d.get('defence') or {}).get('forced_peace_refused') or ()),
            'fp_bought': len((d.get('defence') or {}).get('forced_peace_bought') or ())})
    return out


def _stat(xs):
    xs = [x for x in xs if isinstance(x, (int, float)) and not isinstance(x, bool)]
    return {'n': len(xs), 'min': min(xs), 'median': median(xs), 'max': max(xs)} if xs else {'n': 0}


def aggregate(revs, by=('faction', 'route')):
    """Group the per-faction records of `revs` by the dimensions `by` (subset of DIMS)."""
    bad = [d for d in by if d not in DIMS]
    if bad:
        raise ValueError(f'unknown dimension {bad}; choose from {DIMS}')
    groups = defaultdict(list)
    for rev in revs:
        for r in faction_rows(rev):
            groups[tuple(r[d] for d in by)].append(r)
    out = []
    for key in sorted(groups, key=lambda k: tuple(str(x) for x in k)):
        rs = groups[key]
        matches = {r['session'] for r in rs}
        kinds = defaultdict(lambda: {'matches': set(), 'entries': 0})
        for r in rs:
            for k, n in r['kinds'].items():
                kinds[k]['matches'].add(r['session'])
                kinds[k]['entries'] += n
        windowed = [r for r in rs if r['window'] and not r['is_leader']]
        # counterexamples: eligible matches of the group where a recurring pattern did not occur, and matches where the faction
        # acted against the leader inside the window. They bound a pattern; they are not evidence of better play.
        counter = {k: sorted(matches - v['matches'])[:3] for k, v in kinds.items() if matches - v['matches']}
        acted = sorted({r['session'] for r in windowed if (r['useful_window'] or 0) > 0})[:3]
        took = sorted({r['session'] for r in windowed if r['villages_taken']})[:3]
        out.append({'key': dict(zip(by, key)), 'eligible_matches': len(matches), 'seeds': len({r['seed'] for r in rs if r['seed'] is not None}),
                    'flagged_matches': len({r['session'] for r in rs if r['flags']}),
                    'windows': {'distinct': sum(r['windows'] for r in rs), 'assessed': sum(r['assessed_windows'] for r in rs),
                                'feasible': sum(r['feasible_windows'] for r in rs), 'blocked': sum(r['blocked_windows'] for r in rs),
                                'unknown': sum(r['unknown_windows'] for r in rs)},
                    'counterexamples': {'bad_action_absent_in': counter, 'acted_against_leader_in_window': acted, 'took_a_leader_village': took},
                    'bad_actions': {k: {'affected_matches': len(v['matches']), 'eligible_matches': len(matches), 'entries': v['entries']}
                                    for k, v in sorted(kinds.items())},
                    'push': {'windowed_matches': len({r['session'] for r in windowed}),
                             'gain_window': _stat([r['gain_window'] for r in windowed]),
                             'matches_with_no_useful_action_window': len({r['session'] for r in windowed if r['useful_window'] == 0}),
                             'raids_started_window': _stat([r['raids_window'] for r in windowed]),
                             'base_life_taken': _stat([r['base_life_taken'] for r in windowed]),
                             'leader_h_removed': _stat([r['leader_h_removed'] for r in windowed]),
                             'forced_peace_refused': sum(r['fp_refused'] for r in rs), 'forced_peace_bought': sum(r['fp_bought'] for r in rs)}})
    return out


def format_aggregate(groups):
    lines = []
    for g in groups:
        k = ', '.join(f'{a} {b}' for a, b in g['key'].items())
        bad = '; '.join(f'{n} {v["affected_matches"]}/{v["eligible_matches"]} matches ({v["entries"]} entries)' for n, v in g['bad_actions'].items()) or 'none'
        p = g['push']
        lines.append(f'{k}: {g["eligible_matches"]} matches, {g["seeds"]} seeds | bad actions: {bad} | push: windowed {p["windowed_matches"]}, '
                     f'windows {g["windows"]["feasible"]} feasible / {g["windows"]["assessed"]} assessed / {g["windows"]["unknown"]} unknown (of {g["windows"]["distinct"]}), '
                     f'no useful action in window {p["matches_with_no_useful_action_window"]}, gain in window {p["gain_window"]}, '
                     f'base life taken {p["base_life_taken"]}, leader h removed {p["leader_h_removed"]} | counterexamples: {g["counterexamples"]}')
    return lines


def _session_key(rev):
    return f"{(rev.get('source_sha256') or '?')[:16]}-s{rev.get('session')}"


def _base_dims(rev, f):
    ctx = rev.get('context') or {}
    push_f = ((rev.get('push') or {}).get('faction') or {}).get(f) or {}
    fin = ((rev.get('factions') or {}).get(f) or {}).get('finish') or {}
    ph = (push_f.get('vs_leader') or {}).get('campaign_max_phase')
    return {
        'session': _session_key(rev),
        'seed': ctx.get('seed'),
        'faction': f,
        'scenario': ctx.get('scenario') or 'unknown',
        'build': (ctx.get('build') or 'unknown')[:10],
        'opposition': _opposition(ctx),
        'seat': 'slot' if ctx.get('seat') == f else 'other' if ctx.get('seat') else 'unknown',
        'phase': PHASES[int(ph)] if ph is not None and 0 <= int(ph) < len(PHASES) else ('leader' if push_f.get('leader') else 'none'),
        'route': fin.get('route') or 'unknown',
    }


def _dedup_revs(revs):
    seen = {}
    for rev in revs:
        if not isinstance(rev, dict):
            continue
        key = (rev.get('source_sha256') or id(rev), rev.get('session'))
        seen.setdefault(key, rev)
    return list(seen.values())


def aggregate_combat(revs, by=('faction', 'opening_type')):
    """Group recurring combat openings and incidents by eligible matches, independent maps, and opening type.

    Deduplicates reviews by (source_sha256, session) and counts each affected match and opening at most once,
    so repeated log lines never increase priority or counts.
    """
    bad = [d for d in by if d not in COMBAT_DIMS]
    if bad:
        raise ValueError(f'unknown combat dimension {bad}; choose from {COMBAT_DIMS}')
    base_dims = tuple(d for d in by if d in DIMS)
    unique_revs = _dedup_revs(revs)

    # Track eligible matches & independent maps per base_dims key
    eligible_by_base = defaultdict(lambda: {'matches': set(), 'maps': set(), 'unknown_map_matches': set()})
    groups = defaultdict(lambda: {
        'base_key': None, 'matches_with_opening': set(), 'maps_with_opening': set(),
        'unknown_map_matches': set(), 'openings': set(), 'confirmed_openings': set(),
        'incidents': defaultdict(lambda: {
            'matches': set(), 'maps': set(), 'unknown_map_matches': set(),
            'openings': set(), 'lost_pr': [], 'elapsed_s': [],
        }),
    })

    for rev in unique_revs:
        combat = rev.get('combat')
        if not combat:
            continue
        sk = _session_key(rev)
        facs = list(combat.get('factions') or ())
        for f in (rev.get('factions') or ()):
            if f not in facs:
                facs.append(f)
        dims_by_f = {}
        for f in facs:
            bd = _base_dims(rev, f)
            dims_by_f[f] = bd
            bk = tuple(bd[d] for d in base_dims)
            eb = eligible_by_base[bk]
            eb['matches'].add(sk)
            if bd['seed'] is not None:
                eb['maps'].add(bd['seed'])
            else:
                eb['unknown_map_matches'].add(sk)

        for op in combat.get('openings') or ():
            f = op.get('actor')
            if not f:
                continue
            bd = dims_by_f.get(f) or _base_dims(rev, f)
            rec = dict(bd, opening_type=op.get('opening_type') or 'unknown',
                       outcome_class=op.get('outcome_class') or 'unknown')
            gk = tuple(rec[d] for d in by)
            bk = tuple(bd[d] for d in base_dims)
            g = groups[gk]
            g['base_key'] = bk
            g['matches_with_opening'].add(sk)
            if bd['seed'] is not None:
                g['maps_with_opening'].add(bd['seed'])
            else:
                g['unknown_map_matches'].add(sk)
            okey = op.get('opening_key') or f"{sk}:{f}:{op.get('target_id')}:{op.get('opening_seq')}"
            g['openings'].add(okey)
            m = op.get('measures') or {}
            if m.get('owner_became_actor') or (m.get('neutral_observed') and not m.get('fallback_action_omitted')) \
                    or m.get('confirmed_removal') is True or m.get('outcome_state') == 'destroyed' \
                    or m.get('elimination_confirmed'):
                g['confirmed_openings'].add(okey)

        for f, incs in (combat.get('incidents_by_faction') or {}).items():
            bd = dims_by_f.get(f) or _base_dims(rev, f)
            bk = tuple(bd[d] for d in base_dims)
            # Deduplicate incidents per (opening_key, incident_kind) so repeated lines never inflate counts
            seen_oi = set()
            for inc in incs:
                ik = inc.get('incident_kind') or 'unknown'
                okey = inc.get('opening_key') or f"{sk}:{f}:{ik}"
                if (okey, ik) in seen_oi:
                    continue
                seen_oi.add((okey, ik))
                rec = dict(bd, opening_type=inc.get('opening_type') or 'unknown',
                           outcome_class=inc.get('outcome_class') or 'unknown')
                gk = tuple(rec[d] for d in by)
                g = groups[gk]
                g['base_key'] = bk
                g['matches_with_opening'].add(sk)
                if bd['seed'] is not None:
                    g['maps_with_opening'].add(bd['seed'])
                else:
                    g['unknown_map_matches'].add(sk)
                iv = g['incidents'][ik]
                iv['matches'].add(sk)
                if bd['seed'] is not None:
                    iv['maps'].add(bd['seed'])
                else:
                    iv['unknown_map_matches'].add(sk)
                iv['openings'].add(okey)
                cost = inc.get('cost') or {}
                if isinstance(cost.get('lost_pr'), (int, float)):
                    iv['lost_pr'].append(cost['lost_pr'])
                if isinstance(cost.get('elapsed_s'), (int, float)):
                    iv['elapsed_s'].append(cost['elapsed_s'])

    out = []
    for key in sorted(groups, key=lambda k: tuple(str(x) for x in k)):
        g = groups[key]
        eb = eligible_by_base[g['base_key']]
        ranked_incs = []
        for ik, iv in g['incidents'].items():
            risk = (max(iv['lost_pr']) if iv['lost_pr'] else 0.0) + (max(iv['elapsed_s']) / 600.0 if iv['elapsed_s'] else 0.0)
            ranked_incs.append({
                'incident_kind': ik,
                'affected_matches': len(iv['matches']),
                'eligible_matches': len(eb['matches']),
                'independent_maps': len(iv['maps']),
                'unknown_map_matches': len(iv['unknown_map_matches']),
                'distinct_openings': len(iv['openings']),
                'lost_pr': _stat(iv['lost_pr']),
                'elapsed_s': _stat(iv['elapsed_s']),
                '_rank': (len(iv['matches']), len(iv['maps']), round(risk, 3), len(iv['openings'])),
            })
        ranked_incs.sort(key=lambda x: (-x['_rank'][0], -x['_rank'][1], -x['_rank'][2], -x['_rank'][3], x['incident_kind']))
        incidents_clean = [{k: v for k, v in x.items() if k != '_rank'} for x in ranked_incs]
        out.append({
            'key': dict(zip(by, key)),
            'eligible_matches': len(eb['matches']),
            'eligible_independent_maps': len(eb['maps']),
            'matches_with_opening': len(g['matches_with_opening']),
            'independent_maps': len(g['maps_with_opening']),
            'unknown_map_matches': len(g['unknown_map_matches']),
            'openings': len(g['openings']),
            'confirmed_openings': len(g['confirmed_openings']),
            'incidents': incidents_clean,
        })
    return out


def format_combat_aggregate(groups):
    lines = []
    for g in groups:
        k = ', '.join(f'{a} {b}' for a, b in g['key'].items())
        incs = '; '.join(
            f'{x["incident_kind"]} {x["affected_matches"]}/{x["eligible_matches"]} matches '
            f'({x["independent_maps"]} maps, {x["distinct_openings"]} openings)'
            for x in g['incidents']
        ) or 'none'
        lines.append(
            f'{k}: {g["matches_with_opening"]}/{g["eligible_matches"]} eligible matches, '
            f'{g["independent_maps"]} independent maps ({g["unknown_map_matches"]} unknown-map), '
            f'{g["confirmed_openings"]}/{g["openings"]} confirmed openings | incidents: {incs}'
        )
    return lines


def main(argv=None):
    """python tools/strategyagg.py [--cache DIR] [--by DIM ...] [--combat]: print the groups of the cached reviews."""
    import argparse
    import strategyreview
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--cache', default=str(strategyreview.CACHE_DIR))
    ap.add_argument('--by', nargs='+', default=None)
    ap.add_argument('--combat', action='store_true', help='group recurring combat openings and incidents')
    args = ap.parse_args(argv)
    revs = list(strategyreview.load_cached(args.cache).values())
    if args.combat:
        by = tuple(args.by or ('faction', 'opening_type'))
        print(f'{len(revs)} cached sessions (analyzer {strategyreview.ANALYZER_VERSION}); combat openings by eligible matches, independent maps, and opening type')
        print('\n'.join(format_combat_aggregate(aggregate_combat(revs, by))))
    else:
        by = tuple(args.by or ('faction', 'route'))
        print(f'{len(revs)} cached sessions (analyzer {strategyreview.ANALYZER_VERSION}); pattern findings, not a verdict on AI quality, no ranking')
        print('\n'.join(format_aggregate(aggregate(revs, by))))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
