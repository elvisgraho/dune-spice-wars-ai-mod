"""Push-to-victory per faction and the bad-action ledger of one session (docs/STRATEGY-FEEDBACK.md 2, 3, 6).

A pure reader of the review's cut rows (`strategyreview.review` calls `analyze`). Facts only: every number comes from a
row and every entry carries its log lines. A choice no row shows is never inferred; a cost no row shows is `unknown`.

- The leader is the one the AIs' public consensus rows name at the time (`bkill act leader`, tgt; docs/LOG-CONTRACT.md): the
  ledger judges each row against the leader in force at that row's game time, never the match winner (hindsight). The push
  counts are against the leader in force at the cut and say so. An archive with no consensus row falls back to the winner (milestone /
  win holder, else the highest last `vheg` h) and the output says `hindsight`. The 20k window opens at the
  first `vheg` row with h >= 20000 of any faction and ends at the cut. Without such a row only the whole match is shown.
- Push (per faction): own route progress (vheg h, choam bp, cnact invest / vote clicks, the faction's own campaign against the
  leader) against what it did to the leader (raids, siege orders and their ends, campaign phase, base life, net leader h
  drops with co-timed captures, ballots whose objective is deny / dilute, funding refused by the dlead gate) against what
  rows show it spent. Resources: only what a row carries (chbuy cost, dsend cost, settled trades, snap stocks).
- Bad actions: only what rows can support, each with a reason and the rows that show it (`LEDGER_KINDS`).
  Things the rows cannot show are in `UNSUPPORTED`; they are never guessed.
"""
from collections import Counter, defaultdict

VERSION = 5
H_WIN = 30000
H_WINDOW = 20000
ACTIVE = ('intervene', 'disrupt', 'deny', 'accelerate')
SIEGE = ('Annex', 'Liberate', 'Pillage')
TAKE = ('Annex', 'Liberate')      # sieges that change the village owner
PACT_S = 120                      # a war declared within this many game s of a pact with the same partner is contradictory
LINE1_BP, LINE2_BP = 1000, 3000      # CHOAM level lines in basis points (data CMarket_Bonus_Thresholds 0.1 / 0.3; REVERSING "CHOAM market")
DRAIN_S = 300                     # a leader h drop is attributed to a capture that ended within this many game s before it
ORDER_TYPES = {1: 'Military', 2: 'Defense', 4: 'Resupply', 5: 'Discovery', 6: 'Patrol'}
TRUCE_TICK_S = 1.0                # join window (game s) for same-tick dtrt / dstat / cnr / cnv / uleave rows
CONCURRENT_DEF_S = 2.0            # diagnostic window (game s) for concurrent same-faction Defense orders
ELAPSED_NOTE = 'diagnostic only; time already spent is a sunk cost'
LEDGER_KINDS = {
    'fed_leader_trade': 'a settled trade with the leader while the actor planned against it or the leader was past 20k',
    'truce_with_leader': 'a truce / pact with the leader accepted or offered under the same condition',
    'ballot_for_leader': 'a council ballot that named the leader as beneficiary (cnact vote ch), same condition',
    'siege_abandoned': 'a siege order (Annex / Liberate / Pillage) cancelled in phase 5 after it began (excluding world cancels, deliberate redeploys, council truces, and sinc incoming-force retreats); cost not in rows',
    'siege_cancelled_early': 'a siege order cancelled before the siege phase (its end row names the phase) for a reason that is the actor\'s own: no world cancel (tcan place 5 / 6 / 7) and no deliberate redeploy (dstop from raid / drain / disc / ops); cost not in rows',
    'siege_failed': 'a siege walk-plan failure (wfail): the order could not be built',
    'shares_no_route': 'CHOAM shares bought above the first level line (10%) and held under the second (30%), no CHOAM finish forecast in any later row of the actor, and the leader not on a CHOAM route',
    'declared_war_after_pact': 'a war declared within 120 s of a pact with the same partner',
    'force_peace_refused': 'a ForcePeace purchase the engine refused (dsend r != 1, no charge); the defence it was for did not happen',
    'idle_in_window': 'from the 20k mark to the cut no row shows an action against the leader or a gain of own Hegemony',
}
UNSUPPORTED = ('operations that failed other than wfail walk failures (row shapes of opcfail / sxfail carry no cost)',
               'armies idle (rows show orders and campaign samples, not an army that stood still)',
               'Annex / siege Authority cost (not in any row; the stock is in snap au)',
               'shares with a block effect (the rows give no vote threshold to block)')


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v


# a siege cancel that is not a bad action of the actor: the world ended it (`tcan` place 5 owner at Peace, 6 target cannot be attacked,
# 7 besieged by another: docs/TESTBED.md `tcan`), the actor redeployed the armies on purpose (`dstop` from the raid / drain / discovery /
# ops builders, which take the armies for another order), or the incoming-force siege keep (`stop` with `rc == 'sinc'`) pulled back
# from an unwinnable fight
EXTERNAL_TCAN = (5, 6, 7)
REDEPLOY_SRC = ('raid.', 'drain.', 'disc.', 'ops')
RETREAT_KEEP_RC = ('sinc',)


def _not_a_bad_action(w):
    if not w:
        return False
    if w.get('e') == 'tcan':
        return w.get('w') in EXTERNAL_TCAN
    if w.get('e') == 'stop':
        return _clean_src(w.get('rc')) in RETREAT_KEEP_RC
    return w.get('e') == 'dstop' and str(w.get('src') or '').startswith(REDEPLOY_SRC)


def _own(t):
    return t.get('o') if isinstance(t, dict) else None


def _res(lst):
    out = Counter()
    for x in lst or ():
        if isinstance(x, dict) and _num(x.get('qty')) and x.get('res'):
            out[str(x['res'])] += x['qty']
    return out


def _val(cost):
    return sum(v for v in cost.values() if _num(v))


def _fmt_cost(cost):
    return ', '.join(f'{v:g} {k}' for k, v in cost.items()) if cost else 'unknown'


def _at(series, g):
    out = None
    for x in series:
        if x[0] > g:
            break
        out = x
    return out


def _sess(r):
    return r.get('_session', 1)


def _line(r):
    return r.get('_line') if r else None


def _lines(*items):
    return sorted({x for x in items if x is not None})


def _arm_ids(text):
    return [int(p.split('/')[0]) for p in (text or '').split('|') if p and p[0].isdigit()]


def _clean_src(src):
    return None if src in (None, '', '<none>') else str(src)


def _base_type(t):
    return (t or '').split('(')[0]


def _order_type_name(bt, order_row=None):
    if bt is not None:
        try:
            name = ORDER_TYPES.get(int(bt))
            if name:
                return name
        except (TypeError, ValueError):
            pass
    return _base_type((order_row or {}).get('type')) or '?'


def _int_or(v):
    return int(v) if _num(v) and float(v).is_integer() else v


def _match_tkeeps(tkeeps, orders, meta):
    """Join `tkeep` rows (which carry no `oid`) to live orders by (session, faction), army id, phase, and unit count.
    Returns (by_key, unmatched) where `by_key[(s, oid)]` is a list of matched tkeep dicts."""
    by_key = defaultdict(list)
    by_sf = defaultdict(list)
    for key, rec in meta.items():
        if rec['faction']:
            by_sf[(key[0], rec['faction'])].append((key, rec))
    unmatched = []
    for r in tkeeps:
        s, g, f = _sess(r), r.get('g'), r.get('f')
        rline = _line(r)
        a = r.get('a') if isinstance(r.get('a'), dict) else {}
        aid = _int_or(a.get('id'))
        ph, n = _int_or(r.get('ph')), _int_or(r.get('n'))
        if not _num(g) or not f:
            unmatched.append(r)
            continue
        scored = []
        for key, rec in by_sf.get((s, f), ()):
            if rec['start_g'] is not None:
                if g < rec['start_g'] - 1e-6:
                    continue
                if abs(g - rec['start_g']) <= 1e-6 and rline is not None and rec['start_line'] is not None and rline < rec['start_line']:
                    continue
            if rec['end_g'] is not None and g > rec['end_g'] + TRUCE_TICK_S:
                continue
            o_ph = rec['phase_at'](g)
            if o_ph is not None and ph is not None and o_ph != ph:
                continue
            in_arm = aid is not None and aid in rec['arm']
            n_before = rec['n_at'](g)
            n_ok = _num(n) and _num(n_before) and int(n_before) == int(n) + 1
            if in_arm and n_ok:
                tier = 1
            elif in_arm and (n_before is None or not _num(n) or int(n) < int(n_before)):
                tier = 2
            elif not rec['arm'] and o_ph is not None and ph is not None and o_ph == ph and n_ok:
                tier = 3
            else:
                continue
            scored.append((tier, key, rec))
        if not scored:
            unmatched.append(r)
            continue
        best = min(x[0] for x in scored)
        winners = [x for x in scored if x[0] == best]
        ambig = len(winners) > 1
        for tier, key, rec in winners:
            if _num(n):
                rec['n_hist'].append((g, int(n)))
                rec['n_hist'].sort(key=lambda x: x[0])
            by_key[key].append({'army_id': aid, 'n': n, 'ph': ph, 'g': g, 'line': rline,
                                'match_tier': tier, 'ambiguous': ambig})
    return by_key, unmatched


def attribute_orders(rows, only_cancelled=False, lo=None, hi=None, include_open=False):
    """Join `order`, `phase`, `end`, `stop`, `ocan`, `uleave`, `tkeep`, `wfail`, `tcan`, `dstop`, `dtrt`, `dstat`
    and council outcomes (`cnr`, `cnv`) by session, order, and affected parties.

    Separates:
      - `observed_cause`: a row that directly observes why the order ended (diplomatic truce on `AIOrders.onEvent`
        with co-timed War->Peace `dstat`/`dtrt` + optional `DiplomaticCongresses` council outcome; `uleave` /
        `AIOrder.removeUnit`; `wfail`; `tcan`; `dstop`).
      - `possible_interference`: overlapping / concurrent rows that do not prove they cancelled the order (`ocan`
        overlap, matched `tkeep` survival trim, concurrent same-faction Defense orders).
      - `status`: `'observed'`, `'possible_interference'`, `'unknown'`, or `'survived'` (non-Cancel orders).

    `ocan` alone is never classified as a kill (`killed_by_overlap` is always False). Elapsed time (`elapsed_s`) is
    reported strictly as diagnostic evidence, never as a sunk-cost justification."""
    inwin = lambda g: g is not None and (lo is None or g >= lo * 60) and (hi is None or g < hi * 60)  # noqa: E731
    by = defaultdict(list)
    for r in rows:
        if isinstance(r, dict) and r.get('e'):
            by[r['e']].append(r)

    orders = {}
    phases = defaultdict(list)
    ends = {}
    stops = {}
    dstops = defaultdict(list)
    ocans = defaultdict(list)
    uleaves = defaultdict(list)
    wfails = defaultdict(list)
    tcans = defaultdict(list)

    for r in by['order']:
        if r.get('oid') is not None and _num(r.get('g')):
            orders.setdefault((_sess(r), r['oid']), r)
    for r in by['phase']:
        if r.get('oid') is not None and _num(r.get('g')):
            phases[(_sess(r), r['oid'])].append(r)
    for r in by['end']:
        if r.get('oid') is not None and _num(r.get('g')):
            ends.setdefault((_sess(r), r['oid']), r)
    for r in by['stop']:
        if r.get('oid') is not None and _num(r.get('g')):
            stops.setdefault((_sess(r), r['oid']), r)
    for r in by['dstop']:
        if r.get('oid') is not None and _num(r.get('g')):
            dstops[(_sess(r), r['oid'])].append(r)
    for r in by['ocan']:
        if r.get('oid') is not None and _num(r.get('g')):
            ocans[(_sess(r), r['oid'])].append(r)
    for r in by['uleave']:
        if r.get('oid') is not None and _num(r.get('g')):
            uleaves[(_sess(r), r['oid'])].append(r)
    for r in by['wfail']:
        if r.get('oid') is not None and _num(r.get('g')):
            wfails[(_sess(r), r['oid'])].append(r)
    for r in by['tcan']:
        if r.get('oid') is not None and _num(r.get('g')):
            tcans[(_sess(r), r['oid'])].append(r)

    all_keys = set(orders) | set(ends) | set(stops) | set(ocans) | set(uleaves) | set(wfails) | set(tcans)
    meta = {}
    def_by_sf = defaultdict(list)
    for key in all_keys:
        o = orders.get(key)
        e = ends.get(key)
        st = stops.get(key)
        faction = (o or e or st or {}).get('f') or next(
            (r.get('f') for r in (ocans[key] + uleaves[key] + wfails[key] + tcans[key]) if r.get('f')), None)
        arm = set()
        for src_r in [o, e, st] + phases[key] + uleaves[key]:
            if src_r:
                arm.update(_arm_ids(src_r.get('arm')))
        ph_hist = []
        if o and o.get('ph') is not None:
            ph_hist.append((o['g'], _int_or(o['ph'])))
        for p in phases[key]:
            # `phase` logs the new phase (`to` / first row) and then the old phase (`ph` / second row) at the same `g`
            p_val = p.get('to') if p.get('to') is not None else p.get('ph')
            if p_val is not None:
                ph_hist.append((p['g'], _int_or(p_val)))
        for x in ocans[key] + uleaves[key]:
            if x.get('ph') is not None:
                ph_hist.append((x['g'], _int_or(x['ph'])))
        ph_hist.sort(key=lambda x: x[0])
        n_hist = []
        for src_r in [o] + phases[key]:
            if src_r and _num(src_r.get('n')):
                n_hist.append((src_r['g'], int(src_r['n'])))
        n_hist.sort(key=lambda x: x[0])
        end_row = e or st
        end_g = end_row['g'] if end_row else None
        start_g = o['g'] if o else None

        def _phase_at(g, _ph=ph_hist, _e=e, _st=st):
            x = _at(_ph, g)
            if x:
                return x[1]
            v = (_e or _st or {}).get('ph')
            return _int_or(v) if v is not None else None

        def _n_at(g, _nh=n_hist):
            x = _at(_nh, g)
            return x[1] if x else None

        meta[key] = {'faction': faction, 'arm': arm, 'start_g': start_g, 'start_line': _line(o), 'end_g': end_g,
                     'phase_at': _phase_at, 'n_at': _n_at, 'n_hist': n_hist}
        if o and _base_type(o.get('type')) == 'Defense' and faction:
            def_by_sf[(key[0], faction)].append(o)

    tkeeps_by_key, _ = _match_tkeeps(sorted(by['tkeep'], key=lambda x: x.get('g') or 0), orders, meta)

    peace_by_s = defaultdict(list)
    for r in by['dstat'] + by['dtrt']:
        if _num(r.get('g')) and r.get('st0') == 'War' and r.get('st1') == 'Peace' and r.get('f') and r.get('to'):
            peace_by_s[_sess(r)].append(r)
    cnr_by_s = defaultdict(list)
    for r in by['cnr']:
        if _num(r.get('g')) and r.get('r') == 'DiplomaticCongresses' and (_num(r.get('v0')) or 0) > 0:
            cnr_by_s[_sess(r)].append(r)
    cnv_by_key = defaultdict(list)
    for r in by['cnv']:
        if r.get('r') == 'DiplomaticCongresses':
            cnv_by_key[(_sess(r), r.get('n'), r.get('r'))].append(r)

    out = []
    for key in all_keys:
        s, oid = key
        o = orders.get(key)
        e = ends.get(key)
        st = stops.get(key)
        oc_list = sorted(ocans[key], key=lambda x: x['g'])
        ul_list = sorted(uleaves[key], key=lambda x: x['g'])
        tk_list = sorted(tkeeps_by_key.get(key, ()), key=lambda x: x['g'])
        wf_list = sorted(wfails[key], key=lambda x: x['g'])
        tc_list = sorted(tcans[key], key=lambda x: x['g'])
        ds_list = sorted(dstops[key], key=lambda x: x['g'])
        if not include_open and not (e or st or oc_list or ul_list or tk_list or wf_list or tc_list):
            continue
        end_row = e or st
        end_g = end_row['g'] if end_row else None
        start_g = o['g'] if o else None
        outcome = (e or st or {}).get('why') or 'open'
        if only_cancelled and outcome != 'Cancel':
            continue
        ref_g = end_g if end_g is not None else (oc_list[-1]['g'] if oc_list else (ul_list[-1]['g'] if ul_list else start_g))
        if (lo is not None or hi is not None) and not inwin(ref_g):
            continue
        faction = meta[key]['faction']
        o_tgt = (o or {}).get('tgt') if isinstance((o or {}).get('tgt'), dict) else {}
        e_tgt = (end_row or {}).get('tgt') if isinstance((end_row or {}).get('tgt'), dict) else {}
        tgt = e_tgt or o_tgt or ((oc_list[0].get('tgt') if oc_list and isinstance(oc_list[0].get('tgt'), dict) else {}) if oc_list else {})
        o0 = o_tgt.get('o') if o_tgt else None
        o1 = e_tgt.get('o') if e_tgt else (end_row or {}).get('tf')
        target_owners = {x for x in (o0, o1) if x and x != faction}
        parties = sorted({faction} | target_owners) if faction else sorted(target_owners)
        stop_src = _clean_src(st.get('src')) if st else None
        stop_rc = _clean_src(st.get('rc')) if st else None
        elapsed_s = round(end_g - start_g, 1) if (end_g is not None and start_g is not None) else None
        ev_lines = [_line(o), _line(e), _line(st)]

        # Match diplomatic War->Peace transitions and Diplomatic Congresses outcomes near end_g
        matched_tr = []
        council_info = None
        if end_g is not None and faction and target_owners:
            for r in peace_by_s.get(s, ()):
                if abs(r['g'] - end_g) <= TRUCE_TICK_S:
                    tr_parties = {r.get('f'), r.get('to')}
                    if faction in tr_parties and (tr_parties & target_owners):
                        matched_tr.append(r)
            if matched_tr:
                cong = [r for r in cnr_by_s.get(s, ()) if abs(r['g'] - end_g) <= TRUCE_TICK_S]
                if cong:
                    w = cong[0]
                    ballots = [
                        {'f': v.get('f'), 'v': v.get('v'), 'on_winning_side': v.get('w'), 'line': _line(v)}
                        for v in cnv_by_key.get((s, w.get('n'), w.get('r')), ())
                        if v.get('f') in ({faction} | target_owners)
                    ]
                    council_info = {
                        'n': _int_or(w.get('n')),
                        'resolution': w.get('r'),
                        'winner': w.get('wk'),
                        'votes': [_int_or(w.get('v0')), _int_or(w.get('v1'))],
                        'line': _line(w),
                        'ballots': ballots,
                    }

        # Observed cause (only direct cancellation evidence; never `ocan` alone)
        observed = None
        if outcome == 'Cancel':
            near_ul = [r for r in ul_list if end_g is None or abs(r['g'] - end_g) <= TRUCE_TICK_S]
            near_ds = [r for r in reversed(ds_list) if end_g is None or r['g'] <= end_g + TRUCE_TICK_S]
            if matched_tr and stop_src in ('AIOrders.onEvent', None):
                c_lines = [_line(r) for r in matched_tr]
                if council_info:
                    c_lines.append(council_info['line'])
                    c_lines.extend(b['line'] for b in council_info['ballots'])
                observed = {
                    'kind': 'diplomatic_truce',
                    'stop_src': stop_src,
            'stop_rc': stop_rc,
                    'parties': sorted({x for r in matched_tr for x in (r.get('f'), r.get('to')) if x}),
                    'transitions': [{'e': r['e'], 'f': r.get('f'), 'to': r.get('to'), 'k': r.get('k'),
                                     'st0': r.get('st0'), 'st1': r.get('st1'), 'g': r['g'], 'line': _line(r)}
                                    for r in matched_tr],
                    'council': council_info,
                    'lines': _lines(*c_lines),
                }
                ev_lines.extend(c_lines)
            elif wf_list:
                w = wf_list[0]
                observed = {'kind': 'walk_plan_failed', 'reason': w.get('r'), 'g': w['g'], 'lines': _lines(_line(w))}
                ev_lines.append(_line(w))
            elif tc_list:
                w = tc_list[0]
                observed = {'kind': 'termination_cancel', 'w': w.get('w'), 'g': w['g'], 'lines': _lines(_line(w))}
                ev_lines.append(_line(w))
            elif stop_rc and stop_src != 'AIOrder.removeUnit':
                observed = {'kind': 'retreat_cancel', 'rc': stop_rc, 'stop_src': stop_src,
                            'g': st['g'], 'lines': _lines(_line(st))}
                ev_lines.append(_line(st))
            elif near_ul or stop_src == 'AIOrder.removeUnit':
                rems = [{'via': r.get('via'), 'armies': _arm_ids(r.get('arm')), 'n_before': _int_or(r.get('n')),
                         'ph': _int_or(r.get('ph')), 'g': r['g'], 'line': _line(r)} for r in near_ul]
                armies = sorted({aid for x in rems for aid in x['armies']})
                u_lines = _lines(_line(st), *(x['line'] for x in rems))
                observed = {'kind': 'unit_removal', 'stop_src': stop_src, 'removals': rems,
                            'armies': armies, 'lines': u_lines}
                ev_lines.extend(u_lines)
            elif near_ds:
                w = near_ds[0]
                observed = {'kind': 'mod_stop', 'k': w.get('k'), 'src': w.get('src'), 'g': w['g'], 'lines': _lines(_line(w))}
                ev_lines.append(_line(w))
            elif stop_rc:
                observed = {'kind': 'retreat_cancel', 'rc': stop_rc, 'stop_src': stop_src,
                            'g': st['g'], 'lines': _lines(_line(st))}
                ev_lines.append(_line(st))

        # Possible interference (kept strictly separate from observed_cause)
        interference = []
        ocan_by_ids = set()
        for r in oc_list:
            by_oid = r.get('by')
            valid_by = by_oid is not None and (_num(by_oid) and int(by_oid) >= 0)
            if valid_by:
                ocan_by_ids.add(by_oid)
            by_ord = orders.get((s, by_oid)) if valid_by else None
            dt_s = round(end_g - r['g'], 3) if end_g is not None else None
            kept_after = (
                outcome != 'Cancel'
                or any(t['g'] >= r['g'] for t in tk_list)
                or any(u['g'] > r['g'] + 1e-6 for u in ul_list)
                or (dt_s is not None and dt_s > TRUCE_TICK_S)
            )
            interference.append({
                'kind': 'order_overlap',
                'by': _int_or(by_oid) if valid_by else None,
                'bt': _int_or(r.get('bt')),
                'by_type': _order_type_name(r.get('bt'), by_ord),
                'bp': _int_or(r.get('bp')),
                'bn': _int_or(r.get('bn')),
                'sh': _int_or(r.get('sh')),
                'n': _int_or(r.get('n')),
                'ph': _int_or(r.get('ph')),
                'g': r['g'],
                'dt_s': dt_s,
                'same_tick': dt_s is not None and abs(dt_s) <= TRUCE_TICK_S,
                'kept_after': kept_after,
                'line': _line(r),
            })
            ev_lines.append(_line(r))

        for t in tk_list:
            interference.append({
                'kind': 'survived_trim',
                'army_id': t['army_id'],
                'n': t['n'],
                'ph': t['ph'],
                'g': t['g'],
                'ambiguous': t['ambiguous'],
                'line': t['line'],
            })
            ev_lines.append(t['line'])

        if outcome == 'Cancel' and end_g is not None and faction and not (observed and observed['kind'] == 'diplomatic_truce'):
            for d_ord in def_by_sf.get((s, faction), ()):
                d_oid = d_ord.get('oid')
                if d_oid == oid or d_oid in ocan_by_ids:
                    continue
                if -1e-6 <= end_g - d_ord['g'] <= CONCURRENT_DEF_S:
                    interference.append({
                        'kind': 'concurrent_order',
                        'by': _int_or(d_oid),
                        'by_type': _base_type(d_ord.get('type')) or 'Defense',
                        'bp': _int_or(d_ord.get('prio')),
                        'bn': _int_or(d_ord.get('n')),
                        'g': d_ord['g'],
                        'dt_s': round(end_g - d_ord['g'], 3),
                        'line': _line(d_ord),
                    })
                    ev_lines.append(_line(d_ord))

        if observed is not None:
            status = 'observed'
        elif outcome != 'Cancel':
            status = 'survived'
        elif interference:
            status = 'possible_interference'
        else:
            status = 'unknown'

        out.append({
            'session': s,
            'oid': _int_or(oid),
            'faction': faction,
            'type': _base_type((o or end_row or {}).get('type')) or None,
            'act': (o or end_row or {}).get('act'),
            'sa': (o or end_row or (oc_list[0] if oc_list else {})).get('sa'),
            'tgt': tgt.get('p') or tgt.get('k'),
            'target_owner_at_order': o0,
            'target_owner_at_end': o1,
            'parties': parties,
            'start_g': start_g,
            'end_g': end_g,
            'phase': _int_or((end_row or (oc_list[-1] if oc_list else {}) or {}).get('ph')),
            'outcome': outcome,
            'elapsed_s': elapsed_s,
            'elapsed_note': ELAPSED_NOTE,
            'stop_src': stop_src,
            'stop_rc': stop_rc,
            'status': status,
            'observed_cause': observed,
            'possible_interference': interference,
            'killed_by_overlap': False,
            'lines': _lines(*ev_lines),
        })
    out.sort(key=lambda x: (x['session'], x['end_g'] if x['end_g'] is not None else (x['start_g'] or 0), x['oid']))
    return out


def orders_in_window(order_attr, faction, g0, g1, target=None, sub_lo=None):
    """Compact summary of attributed orders of `faction` overlapping `[g0, g1]`.
    `sub_lo`: optional sub-interval start (e.g. campaign selection time inside a longer peace interval) so orders active
    during the campaign wait are tagged without losing earlier peace-interval context."""
    matched = []
    for a in order_attr:
        if a.get('faction') != faction:
            continue
        s, e = a.get('start_g'), a.get('end_g')
        if s is None and e is None:
            continue
        if s is None:
            if not (g0 <= e <= g1):
                continue
        elif e is None:
            if s > g1:
                continue
        elif s > g1 or e < g0:
            continue
        o0, o1 = a.get('target_owner_at_order'), a.get('target_owner_at_end')
        oc = a.get('observed_cause')
        in_sub = None
        if sub_lo is not None:
            in_sub = (e >= sub_lo) if e is not None else True
        matched.append({
            'oid': a['oid'], 'type': a['type'], 'act': a['act'], 'sa': a['sa'], 'tgt': a['tgt'],
            'target_owner': o1 or o0, 'start_g': s, 'end_g': e, 'outcome': a['outcome'],
            'status': a['status'], 'observed_cause': oc['kind'] if oc else None,
            'vs_target': bool(target and target in (o0, o1)), 'in_campaign_wait': in_sub,
            'lines': a['lines'],
        })
    by_to = Counter(f'{x["type"]}:{x["outcome"]}' for x in matched)
    sub_matched = [x for x in matched if x['in_campaign_wait']] if sub_lo is not None else matched
    sub_by_to = Counter(f'{x["type"]}:{x["outcome"]}' for x in sub_matched)
    return {
        'count': len(matched),
        'by_type_outcome': dict(by_to),
        'campaign_wait_count': len(sub_matched) if sub_lo is not None else None,
        'campaign_wait_by_type_outcome': dict(sub_by_to) if sub_lo is not None else None,
        'local_successes': [x for x in sub_matched if x['outcome'] == 'Success' and not x['vs_target']],
        'orders': matched,
    }


_PHASE_NAMES = {0: 'attrition', 1: 'muster', 2: 'go', 3: 'regroup'}


def post_war_followup(brows, end_g, hi_g):
    """Phase changes, strikes (`kstrike`), and base damage after war declaration in `[end_g, hi_g]`."""
    phases, strikes = [], []
    first_muster = first_go = None
    hp_start = hp_min = life_start = life_min = lifemax = first_dmg = min_life_at = None
    for r in brows:
        g = r['g']
        if g < end_g - 0.01 or g > hi_g:
            continue
        act = r.get('act')
        did = int(r['vd']) if _num(r.get('vd')) and r['vd'] > 0 else None
        if act == 'phase':
            fph = int(r['from']) if _num(r.get('from')) else None
            tph = int(r['to']) if _num(r.get('to')) else None
            phases.append({'g': g, 'line': r['_line'], 'did': did, 'from_ph': fph, 'to_ph': tph,
                           'from_name': _PHASE_NAMES.get(fph, str(fph)), 'to_name': _PHASE_NAMES.get(tph, str(tph)),
                           'hp': r.get('hp')})
            if tph == 1 and first_muster is None:
                first_muster = (g, r['_line'])
            if tph == 2 and first_go is None:
                first_go = (g, r['_line'])
        elif act == 'state':
            ph = int(r['ph']) if _num(r.get('ph')) else None
            if ph == 1 and first_muster is None:
                first_muster = (g, r['_line'])
            if ph == 2 and first_go is None:
                first_go = (g, r['_line'])
        elif act == 'kstrike':
            strikes.append({'g': g, 'line': r['_line'], 'did': did, 'why': r.get('why'),
                            'hp': r.get('hp'), 'M': r.get('M'), 'D': r.get('D')})
        if act == 'bcp' and _num(r.get('life')) and _num(r.get('lifemax')) and r['lifemax'] > 0:
            lf, lm = float(r['life']), float(r['lifemax'])
            lifemax = lm
            if life_start is None:
                life_start = lf
            if lf < life_start and first_dmg is None:
                first_dmg = (g, r['_line'])
            if life_min is None or lf < life_min:
                life_min, min_life_at = lf, (g, r['_line'])
        if act in ('state', 'phase', 'kstrike') and _num(r.get('hp')):
            hp = float(r['hp'])
            if hp_start is None:
                hp_start = hp
            if hp_min is None or hp < hp_min:
                hp_min = hp
    fs = strikes[0] if strikes else None
    return {
        'phase_changes': phases,
        'first_muster_g': first_muster[0] if first_muster else None, 'first_muster_line': first_muster[1] if first_muster else None,
        'first_go_g': first_go[0] if first_go else None, 'first_go_line': first_go[1] if first_go else None,
        'strikes': strikes, 'first_strike_g': fs['g'] if fs else None, 'first_strike_line': fs['line'] if fs else None,
        'decl_to_strike_s': round(fs['g'] - end_g, 2) if fs else None,
        'damage': {'hp_start': hp_start, 'hp_min': hp_min,
                   'hp_drop': round(hp_start - hp_min, 2) if hp_start is not None and hp_min is not None else None,
                   'life_start': life_start, 'life_min': life_min, 'lifemax': lifemax,
                   'first_damage_g': first_dmg[0] if first_dmg else None, 'first_damage_line': first_dmg[1] if first_dmg else None,
                   'min_life_g': min_life_at[0] if min_life_at else None, 'min_life_line': min_life_at[1] if min_life_at else None},
    }


def format_attribution(a):
    """Readable one-line diagnostic summary of an `attribute_orders` entry."""
    oc = a.get('observed_cause')
    pi = a.get('possible_interference') or []
    parts = []
    if oc:
        k = oc['kind']
        if k == 'diplomatic_truce':
            c = oc.get('council')
            tr = f'diplomatic truce ({"/".join(oc["parties"])} War->Peace'
            if c:
                tr += f', council #{c["n"]} {c["resolution"]} winner {c["winner"]}'
            if oc.get('stop_src'):
                tr += f', {oc["stop_src"]}'
            parts.append(tr + ')')
        elif k == 'unit_removal':
            arm = ','.join(str(x) for x in oc['armies']) or '?'
            parts.append(f'unit removal (uleave [{arm}], src {oc.get("stop_src") or "none"})')
        elif k == 'walk_plan_failed':
            parts.append(f'walk plan failed ({oc.get("reason")})')
        elif k == 'termination_cancel':
            parts.append(f'termination closure cancel (tcan, place {oc.get("w")})')
        elif k == 'mod_stop':
            parts.append(f'our own stop (dstop {oc.get("k")}, src {oc.get("src")})')
        elif k == 'retreat_cancel':
            parts.append(f'retreat cancel (rc {oc.get("rc")}, src {oc.get("stop_src") or "none"})')
    elif a.get('status') == 'unknown':
        parts.append('no reason row (no wfail, tcan, dstop, uleave, truce or ocan of this order)')
    elif a.get('status') == 'survived':
        parts.append(f'not cancelled (outcome {a.get("outcome")})')
    pi_parts = []
    for x in pi:
        if x['kind'] == 'order_overlap':
            kept = ', kept after' if x.get('kept_after') else ''
            pi_parts.append(f'ocan overlap by {x["by_type"]} {x["by"]} prio {x["bp"]} sharing {x["sh"]}/{x["n"]}{kept}')
        elif x['kind'] == 'survived_trim':
            pi_parts.append(f'tkeep survived trim army {x["army_id"]} n={x["n"]} ph={x["ph"]}')
        elif x['kind'] == 'concurrent_order':
            pi_parts.append(f'concurrent {x["by_type"]} {x["by"]} prio {x["bp"]} n={x["bn"]}')
    if pi_parts:
        label = 'possible interference: ' if not oc else 'also saw: '
        parts.append(label + '; '.join(pi_parts))
    return '; '.join(parts)


class _Idx:
    """Row indexes, built once per session."""

    def __init__(self, rows):
        by = defaultdict(list)
        for r in rows:
            by[r.get('e')].append(r)
        self.by = by
        self.orders, self.ends = {}, {}
        for r in by['order']:
            if r.get('act') == 'ArmySiege' and r.get('oid') is not None:
                self.orders.setdefault(r['oid'], r)
        self.ends, self.stop_rows = {}, {}
        for r in by['end'] + by['stop']:
            if r.get('oid') in self.orders and r['oid'] not in self.ends:
                self.ends[r['oid']] = r
        for r in by['stop']:
            if r.get('oid') in self.orders and r['oid'] not in self.stop_rows:
                self.stop_rows[r['oid']] = r
        self.why = {}   # oid -> the cancel's reason row (wfail / tcan / ocan)
        for r in by['wfail'] + by['tcan'] + by['ocan']:
            self.why.setdefault(r.get('oid'), r)
        self.stops = defaultdict(list)   # oid -> our own `dstop` rows (src names the rule that took the armies off the order)
        for r in by['dstop']:
            if r.get('oid') is not None:
                self.stops[r['oid']].append(r)
        self.leaders = []   # the consensus leader over time: (g, faction, line), one per change (`bkill act leader` rows)
        for r in sorted(by['bkill'], key=lambda x: x['g']):
            if r.get('act') == 'leader' and r.get('tgt') and (not self.leaders or self.leaders[-1][1] != r['tgt']):
                self.leaders.append((r['g'], r['tgt'], r['_line']))
        self.h = defaultdict(list)
        for r in by['vheg']:
            if _num(r.get('h')):
                self.h[r['f']].append((r['g'], r['h'], r['_line']))
        self.vplan = defaultdict(list)
        for r in by['vplan']:
            self.vplan[r['f']].append((r['g'], r.get('plan'), r.get('lead'), r['_line'], r.get('did')))
        self.vdec = defaultdict(list)    # the decision record (absent in old archives): f -> [row]
        for r in by['vdec']:
            self.vdec[r['f']].append(r)
        self.snap = defaultdict(list)
        for r in by['snap']:
            self.snap[r['f']].append((r['g'], r))

    def lead_at(self, g):
        """The consensus leader in force at game time g (None before the first consensus row)."""
        x = _at(self.leaders, g)
        return x[1] if x else None

    def plan_vs(self, f, leader, g):
        x = _at(self.vplan.get(f, ()), g)
        return bool(x and x[1] in ACTIVE and x[2] == leader)


def _hindsight_leader(idx, outcome):
    if outcome.get('category') != 'censored' and outcome.get('faction'):
        return outcome['faction']
    best = max(((s[-1][1], f) for f, s in idx.h.items() if s), default=None)
    return best[1] if best and best[0] > 0 else None


def _leader(idx, outcome, factions):
    """(leader at the cut, basis, since g): the consensus leader in force at the last row; else the winner, as hindsight."""
    if idx.leaders:
        g, f, _ = idx.leaders[-1]
        return f, 'consensus', g
    f = _hindsight_leader(idx, outcome)
    return f, ('hindsight' if f else None), None


def _drops(idx, leader):
    out, s = [], idx.h.get(leader, [])
    for a, b in zip(s, s[1:]):
        if b[1] < a[1]:
            out.append({'g': b[0], 'from': a[1], 'to': b[1], 'line': b[2], 'prev_g': a[0]})
    return out


def _takes(idx, leader):
    """Siege orders against a leader village that ended in Success: (actor, sa, g, line, village)."""
    out = []
    for oid, o in idx.orders.items():
        e = idx.ends.get(oid)
        if _own(o.get('tgt')) == leader and e and e.get('why') == 'Success' and o.get('sa') in TAKE:
            out.append({'actor': o['f'], 'sa': o['sa'], 'g': e['g'], 'line': e['_line'], 'village': (o['tgt'] or {}).get('p')})
    return out


def _trades(idx):
    """Settled trades (dans confirm r 1): sender, acceptor, what each gave, pact or not, offer id."""
    out = []
    for r in idx.by['dans']:
        if r.get('act') == 'confirm' and r.get('r') == 1 and r.get('f') and r.get('from'):
            pact = 'ImproveRelations' in f"{r.get('stre')}{r.get('rtre')}" or r.get('stl') == 'ForcePeace'
            out.append({'g': r['g'], 'line': r['_line'], 'sender': r['from'], 'acceptor': r['f'], 'pact': pact, 'ot': r.get('ot'),
                        'forced': r.get('stl') == 'ForcePeace',   # bought by the sender; the acceptor does not choose it
                        'sgave': _res(r.get('sres')), 'agave': _res(r.get('rres'))})
    return out


def _spent(idx, f, t0, tend):
    sp = Counter()
    for r in idx.by['chbuy']:
        if r['f'] == f and _num(r.get('n')) and r['n'] > 0 and _num(r.get('cost')):
            sp['Solari (shares)'] += r['cost']
    for r in idx.by['dsend']:
        if r['f'] == f and r.get('r') == 1:
            for k, v in _res(r.get('cost')).items():
                sp[f'{k} (offer fee)'] += v
    return sp


def _stock(idx, f, g):
    x = _at([(a, b) for a, b in idx.snap.get(f, ())], g)
    return {k: x[1].get(k) for k in ('sol', 'inf', 'au', 'spi')} if x else None


def analyze(rows, factions, outcome, final_g, camps, forced, force_failed=(), order_attr=None):
    """rows: the review's cut rows. camps: `_Race.camp`. forced: `_Race.forced`. Returns the push dict and the ledger."""
    idx = _Idx(rows)
    leader, leader_basis, leader_since = _leader(idx, outcome, factions)
    hind = leader if leader_basis == 'hindsight' else None
    lead_at = (lambda g: hind) if hind else idx.lead_at   # the leader at a row's own time (the winner only in an archive with no consensus row)
    crossing = min(((s[0][0], f) for f, s in ((f, [x for x in idx.h.get(f, ()) if x[1] >= H_WINDOW]) for f in factions) if s), default=None)
    t0 = crossing[0] if crossing else None
    window = (t0, final_g) if t0 is not None else None
    drops = _drops(idx, leader) if leader else []
    takes = _takes(idx, leader) if leader else []
    trades = _trades(idx)
    for d in drops:   # a drop is co-timed with a capture that ended between the previous row and this one (association, not proof)
        d['by'] = sorted({t['actor'] for t in takes if d['prev_g'] - 1 <= t['g'] <= d['g'] + 1})

    def inwin(g):
        return window is not None and window[0] <= g <= window[1]

    push = {}
    for f in factions:
        hs = idx.h.get(f, [])
        a = _at(hs, t0) if t0 is not None else None
        b = hs[-1] if hs else None
        bps = [(r['g'], r['bp']) for r in idx.by['choam'] if r['f'] == f and _num(r.get('bp'))]
        d = {'faction': f, 'leader': f == leader,
             'heg': {'first': hs[0][1] if hs else None, 'at_window': a[1] if a else None, 'end': b[1] if b else None,
                     'gain_window': (b[1] - a[1]) if a and b else None, 'end_line': b[2] if b else None},
             'choam_bp': {'first': bps[0][1] if bps else None, 'end': bps[-1][1] if bps else None},
             'landsraad': dict(Counter(r.get('act') for r in idx.by['cnact'] if r['f'] == f)),
             'spent': dict(_spent(idx, f, t0, final_g)), 'stock_window': _stock(idx, f, t0) if t0 is not None else None,
             'stock_end': _stock(idx, f, final_g)}
        tr = [t for t in trades if f in (t['sender'], t['acceptor']) and not t['pact']]
        gave, got = Counter(), Counter()
        for t in tr:
            mine, theirs = (t['sgave'], t['agave']) if t['sender'] == f else (t['agave'], t['sgave'])
            gave.update(mine)
            got.update(theirs)
        d['traded'] = {'settled': len(tr), 'gave': dict(gave), 'got': dict(got)}
        if f != leader and leader:
            sieges = [(oid, o) for oid, o in idx.orders.items() if o['f'] == f and _own(o.get('tgt')) == leader]
            ends = Counter(((o.get('sa'), idx.ends[oid].get('why')) if oid in idx.ends else (o.get('sa'), 'open')) for oid, o in sieges)
            raids = [r for r in idx.by['raid'] if r['f'] == f and r.get('act') == 'start' and _own(r.get('tgt')) == leader]
            cp = [c for (cf, _), c in camps.items() if cf == f and c['target_owner'] == leader]
            life = min((c['min_hp'] for c in cp if c['min_hp'] is not None), default=None)
            mine_takes = [t for t in takes if t['actor'] == f]
            removed = [x for x in drops if f in x['by']]
            vs = {'leader': leader, 'leader_basis': leader_basis, 'leader_since': leader_since, 'raids_started': len(raids), 'raids_started_window': sum(inwin(r['g']) for r in raids),
                  'raids_aborted': sum(1 for r in idx.by['raid'] if r['f'] == f and r.get('act') == 'abort'),
                  'sieges': len(sieges), 'sieges_window': sum(inwin(o['g']) for _, o in sieges),
                  'siege_ends': {f'{k[0]}:{k[1]}': v for k, v in ends.items()},
                  'villages_taken': [{'g': t['g'], 'village': t['village'], 'sa': t['sa'], 'line': t['line']} for t in mine_takes],
                  'campaign_max_phase': max((max(c['phases']) for c in cp if c['phases']), default=None),
                  'campaign_go_g': min((c['ph_first_g'][2]['g'] for c in cp if 2 in c['ph_first_g']), default=None),
                  'base_life_min': life, 'base_life_taken': (100 - life) if life is not None else None,
                  'leader_h_removed': sum(x['from'] - x['to'] for x in removed), 'leader_drops': len(removed),
                  'ballots_against': [r['_line'] for r in idx.by['cnact'] if r['f'] == f and r.get('act') == 'vote'
                                      and r.get('obj') in ('deny', 'dilute')],
                  'funding_refused': sum(1 for r in idx.by['dlead'] if r['f'] == f and r.get('to') == leader and r.get('dn') is True),
                  'funding_allowed': sum(1 for r in idx.by['dlead'] if r['f'] == f and r.get('to') == leader and r.get('dn') is False),
                  'absorbed_forced_peace': [{'g': x['g'], 'by': x['actor'], 'cost': x['cost'], 'line': x['line']}
                                            for x in forced if x['to'] == f and x['actor'] == leader]}
            vs['ballots_against'] = len(vs['ballots_against'])
            useful = (vs['raids_started_window'] + vs['sieges_window'] + vs['leader_drops'] + vs['ballots_against']
                      + (1 if (vs['campaign_max_phase'] or 0) >= 1 else 0))
            vs['useful_actions_window'] = useful if window else None
            d['vs_leader'] = vs
        elif leader:
            mine_raids = [r for r in idx.by['raid'] if r['f'] == f and r.get('act') == 'start']
            d['defence'] = {'leader': leader, 'leader_basis': leader_basis, 'leader_since': leader_since, 'forced_peace_bought': [{'g': x['g'], 'on': x['to'], 'cost': x['cost'], 'line': x['line']} for x in forced
                                                    if x['actor'] == f],
                            'forced_peace_refused': [{'g': x['g'], 'on': x['to'], 'why': x['reason'], 'quote': x['quote'], 'line': x['line']}
                                                     for x in force_failed if x['actor'] == f],
                            'raids_started': len(mine_raids), 'raids_started_window': sum(inwin(r['g']) for r in mine_raids),
                            'funding_refused_to_it': sum(1 for r in idx.by['dlead'] if r.get('to') == f and r.get('dn') is True),
                            'funding_allowed_to_it': sum(1 for r in idx.by['dlead'] if r.get('to') == f and r.get('dn') is False),
                            'drops': len(drops), 'drops_h': sum(x['from'] - x['to'] for x in drops)}
        d['decisions'] = _decisions(idx, f)
        push[f] = d
    if order_attr is None:
        order_attr = attribute_orders(rows, only_cancelled=False)
    else:
        order_attr = [a for a in order_attr if a['outcome'] != 'open' or a['possible_interference']]
    attr_by_key = {(a['session'], a['oid']): a for a in order_attr}
    ledger = _ledger(idx, leader, lead_at, factions, trades, push, window, final_g, force_failed, attr_by_key)
    return {'version': VERSION, 'leader': leader, 'leader_basis': leader_basis, 'leader_since': leader_since,
            'winner': outcome.get('faction') if outcome.get('category') != 'censored' else None, 'window': list(window) if window else None,
            'crossing': {'faction': crossing[1], 'g': crossing[0]} if crossing else None, 'faction': push, 'ledger': ledger,
            'order_cancels': [a for a in order_attr if a['outcome'] == 'Cancel'],
            'order_overlaps': [a for a in order_attr if a['outcome'] != 'Cancel' and a['possible_interference']],
            'leader_drops': drops, 'unsupported': list(UNSUPPORTED)}


def _decision(idx, f, g, vd=None):
    """The plan decision that stood at g: the row's own `vd` when it carries one, else the faction's latest `vdec` at or before g.
    A missing `est` / `alt` is reported as absent (the policy makes no such estimate); a missing option is never inferred."""
    rows = idx.vdec.get(f)
    if not rows:   # no decision record (old archive): the plan heartbeat's `did`, when it has one, names the standing plan
        x = _at(idx.vplan.get(f, ()), g)
        return {'did': x[4], 'source': 'vplan', 'resp': x[1], 'target': x[2], 'iv': None, 'bind': None, 'est': 'absent', 'alt': 'absent',
                'line': x[3]} if x and x[4] is not None else None
    r = next((x for x in rows if vd and x.get('did') == vd), None) if vd else None
    src = 'vd' if r else 'time'
    r = r or next((x for x in reversed(rows) if x['g'] <= g), None)
    if not r:
        return None
    return {'did': r.get('did'), 'source': src, 'resp': r.get('why'), 'target': r.get('tgt'), 'iv': r.get('iv'), 'bind': r.get('bind'),
            'est': r.get('est') if r.get('est') not in (None, 'none') else 'absent', 'alt': r.get('alt') if r.get('alt') not in (None, '-', '') else 'absent',
            'line': r['_line']}


def _decisions(idx, f):
    """The faction's decision record (vdec): each new (response, target) with the option the chain tested. `iv rej` = evaluated and
    rejected, `never` = an earlier edge decided first. No `est` / `alt` is an absent estimate, not a missing wait option."""
    return [{'did': r.get('did'), 'g': r['g'], 'line': r['_line'], 'resp': r.get('why'), 'target': r.get('tgt'), 'iv': r.get('iv'),
             'est': r.get('est') if r.get('est') not in (None, 'none') else 'absent', 'alt': r.get('alt') if r.get('alt') not in (None, '-', '') else 'absent'}
            for r in idx.vdec.get(f, ())]


def _entry(kind, f, g, line, cost, reason, lines, idx, leader, vd=None, dg=None, **extra):
    h = _at(idx.h.get(leader, ()), g) if leader else None
    return dict({'decision': _decision(idx, f, g if dg is None else dg, vd), 'kind': kind, 'faction': f, 'g': g, 'line': line, 'cost': dict(cost), 'cost_unknown': not cost, 'reason': reason,
                 'lines': sorted(set(lines)), 'leader_h': h[1] if h else None,
                 'closeness': round(h[1] / H_WIN, 3) if h else None, 'rule': LEDGER_KINDS[kind]}, **extra)


def _ledger(idx, leader, lead_at, factions, trades, push, window, final_g, force_failed=(), attr_by_key=None):
    """leader: the one in force at the cut (route / own-leader reads); lead_at(g): the leader in force at a row's own time. A row
    is judged against lead_at(its g), so a partner of the match winner is not a partner of the leader unless it was the leader then."""
    out = {f: [] for f in factions}
    if not leader:
        return out

    def condition(f, g):
        lead = lead_at(g)
        plan = bool(lead) and idx.plan_vs(f, lead, g)
        h = _at(idx.h.get(lead, ()), g) if lead else None
        past = bool(h and h[1] >= H_WINDOW)
        return (plan or past), ('it had an active plan against the leader' if plan else '') + \
            (' and ' if plan and past else '') + (f'the leader ({lead}) stood at {h[1]:.0f} Hegemony' if past else '')

    seen_pact = []
    for t in trades:
        lead = lead_at(t['g'])
        if lead is None or lead not in (t['sender'], t['acceptor']):
            continue
        f = t['acceptor'] if t['sender'] == lead else t['sender']
        if f == lead:
            continue
        if t['forced'] and f != t['sender']:   # a ForcePeace the leader bought on f: not f's pact choice (the buyer's own side is in `defence`)
            continue
        ok, why = condition(f, t['g'])
        if not ok:
            continue
        gave = t['agave'] if t['sender'] == lead else t['sgave']   # what the actor gave the leader
        got = t['sgave'] if t['sender'] == lead else t['agave']
        if t['pact']:
            seen_pact.append((f, t['g']))
        gate = [r for r in idx.by['dlead'] if r['f'] == f and r.get('to') == lead and r.get('ot') == t['ot']] if t['ot'] else []
        out[f].append(_entry('truce_with_leader' if t['pact'] else 'fed_leader_trade', f, t['g'], t['line'], gave,
                             f'{"truce" if t["pact"] else "trade"} settled with the leader {lead}; {why}; it gave {_fmt_cost(gave)}, got {_fmt_cost(got)}'
                             + (f'; dlead gate row: {"refused" if gate[0].get("dn") else "allowed, fed " + str(gate[0].get("fed"))}' if gate else ''),
                             [t['line']] + [r['_line'] for r in gate], idx, lead))
    for r in idx.by['peace']:
        lead = lead_at(r['g'])
        if r.get('act') == 'accept' and lead and r.get('from') == lead and not any(t['forced'] and t['sender'] == lead and t['acceptor'] == r['f'] and abs(t['g'] - r['g']) <= 5 for t in trades) and r['f'] != lead and not any(a == r['f'] and abs(b - r['g']) <= 5 for a, b in seen_pact):
            ok, why = condition(r['f'], r['g'])
            if ok:
                out[r['f']].append(_entry('truce_with_leader', r['f'], r['g'], r['_line'], {}, f'peace accepted from the leader {lead} (why {r.get("why")}); {why}',
                                          [r['_line']], idx, lead))
    for r in idx.by['cnact']:
        lead = lead_at(r['g'])
        if r.get('act') == 'vote' and lead and r.get('ch') == lead and r['f'] != lead and _num(r.get('want')):
            ok, why = condition(r['f'], r['g'])
            if ok:
                out[r['f']].append(_entry('ballot_for_leader', r['f'], r['g'], r['_line'], {}, f'ballot on {r.get("r")} named the leader {lead} (asked {r["want"]:g} votes); {why}',
                                          [r['_line']], idx, lead, vd=r.get('vd'), votes_asked=r['want']))
    for oid, o in idx.orders.items():
        e = idx.ends.get(oid)
        if not e or e.get('why') != 'Cancel' or o.get('sa') not in SIEGE:
            continue
        life = e['g'] - o['g']
        late = e.get('ph') == 5 and life > 0
        w = idx.why.get(oid)
        if not w:   # our own `dstop` of the order (the last one up to the end row)
            w = next((x for x in reversed(idx.stops.get(oid, ())) if x['g'] <= e['g'] + 1), None)
        if not w:
            w = idx.stop_rows.get(oid)
        if _not_a_bad_action(w):
            continue
        attr = (attr_by_key or {}).get((_sess(o), oid))
        oc = (attr.get('observed_cause') or {}) if attr else {}
        if oc.get('kind') == 'diplomatic_truce' and oc.get('council'):
            continue   # council-forced Diplomatic Congresses truce: not the actor's own bad action (still in push['order_cancels'])
        if oc.get('kind') == 'retreat_cancel' and oc.get('rc') in RETREAT_KEEP_RC:
            continue   # incoming-force siege keep (`sinc`): valid retreat from an unwinnable fight (still in push['order_cancels'])
        if attr:
            cause = format_attribution(attr)
        else:
            cause = (f'walk plan failed ({w.get("r")})' if w and w.get('e') == 'wfail'
                     else f'a new order took its armies (ocan, order {w.get("by")}, type {w.get("bt")})' if w and w.get('e') == 'ocan'
                     else f'termination closure cancel (tcan, place {w.get("w")})' if w and w.get('e') == 'tcan'
                     else f'our own stop (dstop {w.get("k")}, src {w.get("src")})' if w else 'no reason row (no wfail, tcan, ocan or dstop of this order)')
        tgt = dict(o.get('tgt') or {})
        o0 = tgt.get('o')
        if isinstance(e.get('tgt'), dict) and e['tgt'].get('o') != o0:   # the owner changed between the order and its end
            tgt['o'] = e['tgt'].get('o')
            tgt['p'] = f'{tgt.get("p")} (owner {o0 or "neutral"} at the order, {e["tgt"].get("o") or "neutral"} at its end)'
        extra_lines = [o['_line'], e['_line']] + ([w['_line']] if w else []) + (attr['lines'] if attr else [])
        out[o['f']].append(_entry('siege_abandoned' if late else 'siege_cancelled_early', o['f'], e['g'], e['_line'], {},
                                  f'{o.get("sa")} on {tgt.get("p") or tgt.get("k")} ({tgt.get("o") or "neutral"}) cancelled in phase {e.get("ph")} after {life:.0f} s; {cause}',
                                  extra_lines, idx, lead_at(e['g']), dg=o['g'], oid=oid, sa=o.get('sa'),
                                  vs_leader=lead_at(o['g']) in (o0, tgt.get('o')), life_s=round(life, 1),
                                  elapsed_s=attr['elapsed_s'] if attr else round(life, 1), elapsed_note=ELAPSED_NOTE,
                                  attribution=attr))
    for r in idx.by['wfail']:
        tgt = r.get('tgt') or {}
        out[r['f']].append(_entry('siege_failed', r['f'], r['g'], r['_line'], {}, f'{r.get("sa")} on {tgt.get("p") or tgt.get("k")}: {r.get("r")}',
                                  [r['_line']], idx, lead_at(r['g']), oid=r.get('oid')))
    route = _at([(r['g'], r.get('rt')) for r in idx.by['bthreat'] if r['f'] == leader], final_g if final_g is not None else 0)
    for f in factions:
        buys = [r for r in idx.by['chbuy'] if r['f'] == f and _num(r.get('n')) and r['n'] > 0 and _num(r.get('cost'))]
        if f == leader or not buys:
            continue
        later = [r for r in idx.by['choam'] if r['f'] == f and r['g'] >= buys[0]['g'] and _num(r.get('eta')) and r['eta'] < 99]
        if not later and not (route and route[1] == 'choam'):
            # a stake returns something only at a level line (data CMarket_Bonus_Thresholds: 10% Mercenaries + 2 Influence, 30% +15% army
            # power + 200 max Influence): what was bought up to the first line, or that reached the second, is not flagged; the Solari
            # of lots bought above the first line while the faction ended under the second paid for nothing
            held = [r['bp'] for r in idx.by['choam'] if r['f'] == f and _num(r.get('bp'))]
            end_bp = held[-1] if held else buys[-1].get('bp1')
            if _num(end_bp) and end_bp >= LINE2_BP:
                continue
            idle = [r for r in buys if not _num(r.get('bp')) or r['bp'] >= LINE1_BP]
            if not idle:
                continue
            cost = Counter({'Solari': sum(r['cost'] for r in idle)})
            out[f].append(_entry('shares_no_route', f, idle[-1]['g'], idle[-1]['_line'], cost,
                                 f'{len(idle)} of {len(buys)} share purchases (g{idle[0]["g"]:.0f}-g{idle[-1]["g"]:.0f}) bought above the first CHOAM level line '
                                 f'(10%) and the faction ended at {end_bp if _num(end_bp) else "?"} bp, under the second (30%); no CHOAM finish forecast '
                                 f'(eta < 99) in any later choam row; the leader\'s route at the cut was {route[1] if route else "unobserved"}',
                                 sorted({idle[0]['_line'], idle[-1]['_line'], idle[len(idle) // 2]['_line']}), idx, lead_at(idle[-1]['g']), vd=idle[-1].get('vd')))
    for r in idx.by['dwar']:
        if r.get('r') != 1:
            continue
        f, to = r['f'], r.get('to')
        sent = [s for s in idx.by['dsend'] if s['f'] == f and s.get('to') == to and s.get('r') == 1 and s.get('stl') in (None, 'Normal', 'ForcePeace')
                and 'ImproveRelations' in f"{s.get('stre')}{s.get('rtre')}" and 0 <= r['g'] - s['g'] <= PACT_S]
        got = [t for t in trades if t['pact'] and {t['sender'], t['acceptor']} == {f, to} and 0 <= r['g'] - t['g'] <= PACT_S]
        if sent or got:
            cost = _res(sent[0].get('sres')) if sent else (got[0]['sgave'] if got[0]['sender'] == f else got[0]['agave'])
            out[f].append(_entry('declared_war_after_pact', f, r['g'], r['_line'], cost,
                                 f'war on {to} declared {r["g"] - (sent[0]["g"] if sent else got[0]["g"]):.0f} s after a pact with it', [r['_line']] + [x['_line'] if sent else x['line'] for x in (sent or got)],
                                 idx, lead_at(r['g'])))
    for x in force_failed:
        out[x['actor']].append(_entry('force_peace_refused', x['actor'], x['g'], x['line'], {},
                                      f'ForcePeace on {x["to"]} (quote {_fmt_cost(Counter(x["quote"]))}) refused locally: {x["reason"]}; no status change, nothing charged',
                                      [x['line']], idx, lead_at(x['g'])))
    for f, d in push.items():
        v = d.get('vs_leader')
        if v and v['useful_actions_window'] == 0 and (d['heg']['gain_window'] or 0) <= 0:
            out[f].append(_entry('idle_in_window', f, window[0], d['heg']['end_line'], {},
                                 f'between g{window[0]:.0f} and g{window[1]:.0f} no raid, siege, campaign sample, leader h drop or deny ballot against the '
                                 f'leader and no Hegemony gain ({d["heg"]["at_window"]:.0f} -> {d["heg"]["end"]:.0f})',
                                 [d['heg']['end_line']] if d['heg']['end_line'] else [], idx, lead_at(window[0])))
    for f in out:   # rank: nearer to the leader's win first (tenths of 30k), then known cost, then later
        out[f].sort(key=lambda x: (x['kind'] in ('siege_cancelled_early', 'siege_failed') or (x['kind'] == 'siege_abandoned' and not x.get('vs_leader')),
                                   -int((x['closeness'] or 0) * 10), -_val(x['cost']), -x['g']))
    return out


# ---- text --------------------------------------------------------------------------------------------------------

def _g(g):
    return f'g{g:.0f}' if _num(g) else 'g?'


def _basis(x):
    """Which leader a count is against and how it was named: the consensus leader in force at the cut, or the match winner as hindsight."""
    if x.get('leader_basis') == 'consensus':
        return f'{x["leader"]}, the consensus leader at the cut since {_g(x["leader_since"])}'
    return f'{x["leader"]}, the match winner (hindsight: no consensus leader row in this log)'


def push_line(d, window):
    f = d['faction']
    h = d['heg']
    w = f' (window {_g(window[0])}-{_g(window[1])} {h["gain_window"]:+.0f})' if window and h['gain_window'] is not None else ''
    own = f'heg {h["first"] or 0:.0f} -> {h["end"] or 0:.0f}{w}'
    if d['choam_bp']['end']:
        own += f'; CHOAM {d["choam_bp"]["end"] / 100:g}%'
    if d['landsraad']:
        own += '; Landsraad ' + ', '.join(f'{k} {v}' for k, v in d['landsraad'].items())
    spent = dict(d['spent'])
    sp = ('; spent ' + ', '.join(f'{k} {v:g}' for k, v in spent.items())) if spent else ''
    st = d.get('stock_end')
    s0 = d.get('stock_window')
    if st and s0 and st.get('au') is not None and s0.get('au') is not None:
        sp += f'; Authority stock {s0["au"]:.0f} -> {st["au"]:.0f} (spend not logged)'
    tr = d['traded']
    if tr['settled']:
        sp += f'; {tr["settled"]} settled trades gave {_fmt_cost(Counter(tr["gave"]))} got {_fmt_cost(Counter(tr["got"]))}'
    if d.get('vs_leader'):
        v = d['vs_leader']
        ends = ', '.join(f'{k} {n}' for k, n in sorted(v['siege_ends'].items())) or 'none'
        phase = {0: 'attrition', 1: 'muster', 2: 'go', 3: 'regroup'}.get(int(v['campaign_max_phase']), '?') if v['campaign_max_phase'] is not None else 'no campaign'
        vs = (f'vs leader {_basis(v)}: raids started on it {v["raids_started"]} ({v["raids_started_window"]} in window; aborted, any target {v["raids_aborted"]}), sieges {v["sieges"]} ({v["sieges_window"]} in window; {ends}), '
              f'villages taken {len(v["villages_taken"])}, campaign {phase}'
              + (f', base life taken {v["base_life_taken"]:g}%' if v['base_life_taken'] is not None else '')
              + f', leader h removed {v["leader_h_removed"]:g} ({v["leader_drops"]} co-timed drops), ballots against {v["ballots_against"]}, '
                f'refused to fund it {v["funding_refused"]} / allowed {v["funding_allowed"]}')
        if v['absorbed_forced_peace']:
            x = v['absorbed_forced_peace'][0]
            vs += f'; absorbed ForcePeace by {x["by"]} {_g(x["g"])} ({_fmt_cost(Counter(x["cost"]))} paid by it)'
        flag = ''
        if v['useful_actions_window'] == 0 and (h['gain_window'] or 0) <= 0:
            flag = f' | NO ROW SHOWS a useful action in the window {_g(window[0])}-{_g(window[1])}'
        return f'Push {f}: {own} | {vs}{sp}{flag}'
    de = d.get('defence')
    if de:
        fp = '; '.join(f'ForcePeace on {x["on"]} {_g(x["g"])} ({_fmt_cost(Counter(x["cost"]))})' for x in de['forced_peace_bought']) or 'no ForcePeace bought'
        if de['forced_peace_refused']:
            rf = Counter(x['why'] for x in de['forced_peace_refused'])
            fp += f'; {len(de["forced_peace_refused"])} ForcePeace attempts refused locally ({", ".join(f"{k} {n}" for k, n in rf.items())}), nothing charged'
        return (f'Push {f} (leader, {"consensus since " + _g(de["leader_since"]) if de.get("leader_basis") == "consensus" else "hindsight winner"}): {own} | defended: {fp}; raids {de["raids_started"]} started ({de["raids_started_window"]} in the window); '
                f'rivals refused to fund it {de["funding_refused_to_it"]} / allowed {de["funding_allowed_to_it"]}; its h fell {de["drops_h"]:g} in '
                f'{de["drops"]} observed drops{sp}')
    return f'Push {f}: {own}{sp}'


def decision_line(d):
    ds = d.get('decisions') or []
    if not ds:
        return None
    c = Counter(x['iv'] for x in ds)
    est = sum(1 for x in ds if x['est'] == 'absent')
    return (f'Decisions {d["faction"]}: {len(ds)} ({", ".join(f"{x['resp']} vs {x['target']} {_g(x['g'])} iv {x['iv']}" for x in ds[-3:])}); '
            f'evaluated and rejected {c.get("rej", 0)}, never reached {c.get("never", 0)}, chosen {c.get("chosen", 0)}; '
            f'{est} without an expected-effect estimate (absent, not a missing wait option)')


def ledger_line(f, entries, limit=3):
    if not entries:
        return f'Bad actions {f}: none supported by the rows'
    kinds = Counter(e['kind'] for e in entries)
    def one(e):
        dec = e.get('decision')
        dtxt = f' under decision {dec["did"]:g} {dec["resp"]} (iv {dec["iv"]}, est {dec["est"]})' if dec and _num(dec.get('did')) else ''
        lead = f', leader at {e["leader_h"]:.0f}' if e['leader_h'] is not None else ''
        return f'{_g(e["g"])} {e["kind"]} (cost {_fmt_cost(e["cost"])}{lead}){dtxt} lines {e["lines"][:3]}'
    top = '; '.join(one(e) for e in entries[:limit])
    return f'Bad actions {f}: {len(entries)} ({", ".join(f"{k} {n}" for k, n in kinds.most_common())}); top: {top}'


def detail_lines(push):
    out = ['Push to victory and bad-action ledger (full):']
    for f, d in push['faction'].items():
        out.append('  ' + push_line(d, push['window']))
        if decision_line(d):
            out.append('    ' + decision_line(d))
        for e in push['ledger'].get(f, ()):
            out.append(f'    {_g(e["g"])} {e["kind"]} cost {_fmt_cost(e["cost"])} | {e["reason"]} | rule: {e["rule"]} | decision {e["decision"]} | lines {e["lines"]}')
    if push.get('order_cancels'):
        out.append('  Order cancel attribution (elapsed_s is diagnostic only; time already spent is a sunk cost):')
        for a in push['order_cancels']:
            el = f'{a["elapsed_s"]:.1f} s' if a['elapsed_s'] is not None else '?'
            out.append(f'    s{a["session"]} oid {a["oid"]} {a["faction"]} {a["sa"] or a["type"]} -> {a["tgt"]} [{a["status"]}] elapsed {el} | {format_attribution(a)} | lines {a["lines"]}')
    out.append('  Not supported by the rows: ' + '; '.join(push['unsupported']))
    return out
